#!/usr/bin/env python3
"""Навигатор СПО Госуслуг -> PostgreSQL проекта (схема ``sponavigator``).

Открытые эндпоинты (без авторизации и cookies):

  организации:
    POST /api/spo-navigator/public/v1/spoOrganizations?page=0&size=2000
    тело: {"fields": [...]}                     -> массив организаций

  специальности с местами (в одной записи и вуз, и программа):
    POST /api/spo-navigator/public/v2/spoSpecialties?page=0&size=1000&sort=specialtyName,asc
    тело: {"formPaymentCodeList":[],"formEducationCodeList":[],
           "educationLevelCodeList":[],"levelIdList":[],"oksoIdList":[],
           "okpoList":[],"fields":[...]}
    -> {"content": [...], "hasNext": true}

Коды справочников сверены с подписями в карточках на портале:
  formEducationCode  1 очная, 2 заочная, 3 очно-заочная
  formPaymentCode    1 бюджет, 2 платно
  educationLevelCode 1 после 9 класса, 2 после 11 класса (база приёма)
  levelId            1 профессия (ППКРС), 2 специальность (ППССЗ)
  levelBudgetCode    0 платно, 1 федеральный бюджет, 2 бюджет субъекта РФ,
                     3 местный бюджет

Запись идёт через SQLAlchemy в схему ``sponavigator`` той же базы, что и
остальные сервисы: подключение берётся из ``PARSER_DATABASE_URL`` или
``DATABASE_URL``. Повторный запуск обновляет записи по естественным ключам.

Запуск из корня проекта:
    python -m backend.services.gosuslugi_parsers.build_sponavigator
    python -m backend.services.gosuslugi_parsers.build_sponavigator --page-size 1000
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema

from ...db.session import create_database_engine
from .config import (
    API_HOST,
    SPO_ADMISSION_BASES,
    SPO_ADVISORY_LOCK_KEY,
    SPO_BUDGET_LEVELS,
    SPO_DB_SCHEMA,
    SPO_EDUCATION_LEVELS,
    SPO_FORMS_EDUCATION,
    SPO_FORMS_PAYMENT,
    SPO_HEADERS,
    SPO_ORG_FIELDS,
    SPO_ORGANIZATION_UPDATE_COLUMNS,
    SPO_ORGS_PATH,
    SPO_SPEC_FIELDS,
    SPO_SPECS_PATH,
)
from .db_utils import (
    chunked,
    database_error_message,
    ensure_id,
    resolve_database_url,
    upsert_rows,
)
from .schemas import SPO_VIEWS
from .spo_models import (
    AdmissionBase,
    Base,
    BudgetLevel,
    City,
    EducationLevel,
    FormEducation,
    FormPayment,
    Meta,
    Organization,
    Program,
    Qualification,
    Region,
    Specialty,
    Subject,
    program_qualifications,
    program_subjects,
)

# --------------------------------------------------------------------- запросы


def _post(url: str, payload: dict, retries: int = 4) -> object:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(
                url, data=data, headers=SPO_HEADERS, method="POST"
            )
            with urllib.request.urlopen(req, timeout=90) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:200]
            if e.code in (429, 500, 502, 503, 504):
                last_error = RuntimeError(f"HTTP {e.code}")
            else:
                raise RuntimeError(f"HTTP {e.code}: {body}") from e
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            last_error = e
        time.sleep(2**attempt)
    raise RuntimeError(f"Не удалось получить {url}: {last_error}")


def fetch_organizations(page_size: int) -> list[dict]:
    items: dict[str, dict] = {}
    page = 0
    while True:
        url = (
            f"{API_HOST}{SPO_ORGS_PATH}?page={page}&size={page_size}&sort=fullTitle,asc"
        )
        batch = _post(url, {"fields": SPO_ORG_FIELDS})
        if not isinstance(batch, list) or not batch:
            break
        for item in batch:
            okpo = str(item.get("okpo") or "").strip()
            if not okpo:
                continue
            items[okpo] = item
        print(f"  организации, страница {page}: +{len(batch)} (всего {len(items)})")
        if len(batch) < page_size:
            break
        page += 1
    return list(items.values())


def fetch_specialties(page_size: int) -> list[dict]:
    items: dict[str, dict] = {}
    payload = {
        "formPaymentCodeList": [],
        "formEducationCodeList": [],
        "educationLevelCodeList": [],
        "levelIdList": [],
        "oksoIdList": [],
        "okpoList": [],
        "fields": SPO_SPEC_FIELDS,
    }
    page = 0
    while True:
        url = f"{API_HOST}{SPO_SPECS_PATH}?page={page}&size={page_size}&sort=specialtyName,asc"
        response = _post(url, payload)
        content = response.get("content") if isinstance(response, dict) else []
        content = content or []
        has_next = bool(response.get("hasNext")) if isinstance(response, dict) else False
        for item in content:
            spec_id = item.get("id")
            if spec_id is None:
                continue
            items[str(spec_id)] = item
        print(f"  специальности, страница {page}: +{len(content)} (всего {len(items)})")
        if not content or not has_next:
            break
        page += 1
    return list(items.values())


# ------------------------------------------------------------------ нормализация


def clean(value) -> str | None:
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value).replace("\xa0", " ")).strip()
    return text or None


def clean_city(value) -> str | None:
    text = clean(value)
    if not text:
        return None
    text = re.sub(r"^(?:г\.?\s*|город\s+)", "", text, flags=re.IGNORECASE).strip()
    return text or None


def to_int(value) -> int | None:
    if value in (None, ""):
        return None
    digits = re.sub(r"[^\d]", "", str(value))
    return int(digits) if digits else None


def to_float(value) -> float | None:
    if value in (None, ""):
        return None
    try:
        normalized = str(value).replace("\xa0", "").replace(" ", "").replace(",", ".")
        return float(normalized)
    except ValueError:
        return None


def to_bool(value) -> bool | None:
    if value is None:
        return None
    return bool(value)


def split_list(value) -> list[str]:
    text = clean(value)
    if not text:
        return []
    return [part.strip() for part in text.split("|") if part.strip()]


# --------------------------------------------------------------------- загрузка


def _dictionary_rows(specs: list[dict]) -> dict[str, list[dict]]:
    used_levels = {to_int(spec.get("levelId")) for spec in specs} - {None}
    used_bases = {to_int(spec.get("educationLevelCode")) for spec in specs} - {None}
    used_edu = {to_int(spec.get("formEducationCode")) for spec in specs} - {None}
    used_pay = {to_int(spec.get("formPaymentCode")) for spec in specs} - {None}
    used_budget = {to_int(spec.get("levelBudgetCode")) for spec in specs} - {None}

    levels = dict(SPO_EDUCATION_LEVELS)
    levels.update(
        {code: f"уровень {code}" for code in used_levels - set(SPO_EDUCATION_LEVELS)}
    )
    bases = dict(SPO_ADMISSION_BASES)
    bases.update(
        {code: f"база приёма {code}" for code in used_bases - set(SPO_ADMISSION_BASES)}
    )
    edu = dict(SPO_FORMS_EDUCATION)
    edu.update(
        {code: f"форма обучения {code}" for code in used_edu - set(SPO_FORMS_EDUCATION)}
    )
    pay = dict(SPO_FORMS_PAYMENT)
    pay.update({code: f"оплата {code}" for code in used_pay - set(SPO_FORMS_PAYMENT)})
    budget = dict(SPO_BUDGET_LEVELS)
    budget.update(
        {
            code: f"уровень бюджета {code}"
            for code in used_budget - set(SPO_BUDGET_LEVELS)
        }
    )

    return {
        "levels": [{"id": code, "name": name} for code, name in sorted(levels.items())],
        "bases": [{"id": code, "name": name} for code, name in sorted(bases.items())],
        "edu": [
            {"id": code, "code": code, "name": name}
            for code, name in sorted(edu.items())
        ],
        "pay": [
            {"id": code, "code": code, "name": name}
            for code, name in sorted(pay.items())
        ],
        "budget": [
            {"id": code + 1, "code": code, "name": name}
            for code, name in sorted(budget.items())
        ],
    }


def sync_dictionaries(session: Session, specs: list[dict]) -> None:
    rows = _dictionary_rows(specs)
    upsert_rows(
        session, EducationLevel, rows["levels"], ["id"], update_columns=["name"]
    )
    upsert_rows(session, AdmissionBase, rows["bases"], ["id"], update_columns=["name"])
    upsert_rows(
        session, FormEducation, rows["edu"], ["id"], update_columns=["code", "name"]
    )
    upsert_rows(
        session, FormPayment, rows["pay"], ["id"], update_columns=["code", "name"]
    )
    upsert_rows(
        session, BudgetLevel, rows["budget"], ["id"], update_columns=["code", "name"]
    )


def sync_organizations(session: Session, orgs: list[dict], specs: list[dict]) -> int:
    regions: dict[str, int] = {}
    cities: dict[tuple[str, int], int] = {}

    def region_for(name) -> int | None:
        name = clean(name)
        if not name:
            return None
        if name not in regions:
            regions[name] = ensure_id(session, Region, {"name": name}, ["name"])
        return regions[name]

    def city_for(name, region: int | None) -> int | None:
        name = clean_city(name)
        if not name or region is None:
            return None
        key = (name, region)
        if key not in cities:
            cities[key] = ensure_id(
                session,
                City,
                {"name": name, "region_id": region},
                ["name", "region_id"],
            )
        return cities[key]

    rows: dict[str, dict] = {}
    for org in orgs:
        okpo = str(org.get("okpo") or "").strip()
        if not okpo:
            continue
        region_id = region_for(org.get("regionTitle"))
        rows[okpo] = {
            "okpo": okpo,
            "gos_id": to_int(org.get("id")),
            "oktmo": clean(org.get("oktmo")),
            "ogrn": None,
            "short_title": clean(org.get("shortTitle"))
            or clean(org.get("fullTitle"))
            or okpo,
            "full_title": clean(org.get("fullTitle")),
            "city_id": city_for(org.get("city"), region_id),
            "region_id": region_id,
            "phone": clean(org.get("phone")),
            "address": clean(org.get("address")),
            "address_normalized": clean(org.get("addressNormalized")),
            "hostel_provided": to_bool(org.get("hostelProvided")),
            "hostel_capacity": None,
            "has_budget_places": to_bool(org.get("hasBudgetPlaces")),
            "filial": None,
            "visually_impaired": to_bool(org.get("visuallyImpaired")),
            "blind_accessible": to_bool(org.get("blindAccessible")),
            "hearing_accessible": to_bool(org.get("hearingAccessible")),
            "speech_accessible": to_bool(org.get("speechAccessible")),
            "mobility_accessible": to_bool(org.get("mobilityAccessible")),
        }

    existing = set(session.execute(select(Organization.okpo)).scalars())
    for spec in specs:
        okpo = str(spec.get("okpo") or "").strip()
        if not okpo or okpo in rows or okpo in existing:
            continue
        region_id = region_for(spec.get("eduRegionTitle"))
        rows[okpo] = {
            "okpo": okpo,
            "gos_id": None,
            "oktmo": clean(spec.get("eduOrgOktmo")),
            "ogrn": clean(spec.get("eduOrgOgrn")),
            "short_title": clean(spec.get("eduOrgShortTitle"))
            or clean(spec.get("eduOrgFullTitle"))
            or okpo,
            "full_title": clean(spec.get("eduOrgFullTitle")),
            "city_id": city_for(spec.get("eduOrgCity"), region_id),
            "region_id": region_id,
            "phone": clean(spec.get("eduOrgPhone")),
            "address": None,
            "address_normalized": None,
            "hostel_provided": to_bool(spec.get("eduOrgHostelProvided")),
            "hostel_capacity": to_int(spec.get("eduHostelCapacity")),
            "has_budget_places": None,
            "filial": to_bool(spec.get("eduOrgFilial")),
            "visually_impaired": None,
            "blind_accessible": None,
            "hearing_accessible": None,
            "speech_accessible": None,
            "mobility_accessible": None,
        }

    return upsert_rows(
        session,
        Organization,
        list(rows.values()),
        ["okpo"],
        update_columns=SPO_ORGANIZATION_UPDATE_COLUMNS,
    )


def sync_programs(session: Session, specs: list[dict]) -> tuple[int, list[str]]:
    specialties: dict[str, int] = {}
    rows: list[dict] = []
    skipped = 0

    for spec in specs:
        okpo = str(spec.get("okpo") or "").strip()
        program_id = str(spec.get("id") or "").strip()
        code = clean(spec.get("specialtyCode"))
        name = clean(spec.get("specialtyName"))
        if not okpo or not code or not name or not program_id:
            skipped += 1
            continue
        if code not in specialties:
            specialties[code] = ensure_id(
                session,
                Specialty,
                {"code": code, "name": name, "okso_id": to_int(spec.get("oksoId"))},
                ["code"],
            )

        budget_code = to_int(spec.get("levelBudgetCode"))
        rows.append(
            {
                "id": program_id,
                "organization_id": okpo,
                "specialty_id": specialties[code],
                "level_id": to_int(spec.get("levelId")),
                "admission_base_id": to_int(spec.get("educationLevelCode")),
                "form_education_id": to_int(spec.get("formEducationCode")),
                "form_payment_id": to_int(spec.get("formPaymentCode")),
                "budget_level_id": budget_code + 1 if budget_code is not None else None,
                "number_places": to_int(spec.get("numberPlaces")),
                "term_study": clean(spec.get("termStudy")),
                "passing_score": to_float(spec.get("passingScore")),
                "cost_of_study": to_float(spec.get("costOfStudy")),
                "entrance_test": to_bool(spec.get("entranceTest")),
                "medical_certificate": to_bool(spec.get("medicalCertificate")),
                "target_education": to_bool(spec.get("hasTargetEducation")),
                "professionalitet": to_bool(spec.get("professionalitet")),
                "in_demand": to_bool(spec.get("inDemand")),
                "accreditation": to_bool(spec.get("availabilityOfAccreditation")),
                "has_measure": to_bool(spec.get("hasMeasure")),
                "specialty_uuid": clean(spec.get("specialtyId")),
            }
        )

    upsert_rows(session, Program, rows, ["id"])
    return skipped, sorted({row["id"] for row in rows})


def sync_links(session: Session, specs: list[dict], program_ids: list[str]) -> int:
    if not program_ids:
        return 0
    for chunk in chunked(program_ids):
        session.execute(
            delete(program_subjects).where(program_subjects.c.program_id.in_(chunk))
        )
        session.execute(
            delete(program_qualifications).where(
                program_qualifications.c.program_id.in_(chunk)
            )
        )

    subjects: dict[str, int] = {}
    qualifications: dict[str, int] = {}
    known = set(program_ids)
    subject_links: dict[tuple[str, int], dict] = {}
    qualification_links: dict[tuple[str, int], dict] = {}

    for spec in specs:
        program_id = str(spec.get("id") or "")
        if program_id not in known:
            continue
        for name in split_list(spec.get("subjectNames")):
            if name not in subjects:
                subjects[name] = ensure_id(session, Subject, {"name": name}, ["name"])
            subject_links[(program_id, subjects[name])] = {
                "program_id": program_id,
                "subject_id": subjects[name],
            }
        for name in split_list(spec.get("qualificationNames")):
            if name not in qualifications:
                qualifications[name] = ensure_id(
                    session, Qualification, {"name": name}, ["name"]
                )
            qualification_links[(program_id, qualifications[name])] = {
                "program_id": program_id,
                "qualification_id": qualifications[name],
            }

    if subject_links:
        session.execute(pg_insert(program_subjects), list(subject_links.values()))
    if qualification_links:
        session.execute(
            pg_insert(program_qualifications), list(qualification_links.values())
        )
    return len(subject_links) + len(qualification_links)


def write_meta(session: Session, meta: dict) -> None:
    rows = [{"key": key, "value": str(value)} for key, value in meta.items()]
    upsert_rows(session, Meta, rows, ["key"], update_columns=["value"])


def build_database(engine, orgs: list[dict], specs: list[dict], meta: dict) -> dict:
    with engine.begin() as conn:
        conn.execute(select(func.pg_advisory_xact_lock(SPO_ADVISORY_LOCK_KEY)))
        conn.execute(CreateSchema(SPO_DB_SCHEMA, if_not_exists=True))
        Base.metadata.create_all(conn)
        for view in SPO_VIEWS:
            conn.exec_driver_sql(view)

    with Session(engine) as session, session.begin():
        sync_dictionaries(session, specs)
        organizations = sync_organizations(session, orgs, specs)
        skipped, program_ids = sync_programs(session, specs)
        links = sync_links(session, specs, program_ids)
        write_meta(session, meta)

        stats = {
            "организаций": session.scalar(
                select(func.count()).select_from(Organization)
            ),
            "специальностей": session.scalar(
                select(func.count()).select_from(Specialty)
            ),
            "программ": session.scalar(select(func.count()).select_from(Program)),
            "мест": session.scalar(
                select(func.coalesce(func.sum(Program.number_places), 0))
            ),
            "предметов": session.scalar(select(func.count()).select_from(Subject)),
            "квалификаций": session.scalar(
                select(func.count()).select_from(Qualification)
            ),
            "регионов": session.scalar(select(func.count()).select_from(Region)),
            "городов": session.scalar(select(func.count()).select_from(City)),
        }
    stats["_organizations_upserted"] = organizations
    stats["_links"] = links
    stats["_skipped"] = skipped
    return stats


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Навигатор СПО -> PostgreSQL (схема sponavigator)."
    )
    parser.add_argument(
        "--page-size", type=int, default=1000, help="размер страницы специальностей"
    )
    parser.add_argument(
        "--org-page-size", type=int, default=2000, help="размер страницы организаций"
    )
    parser.add_argument(
        "--database-url",
        default=os.getenv("PARSER_DATABASE_URL") or None,
        help="строка подключения; по умолчанию DATABASE_URL из окружения",
    )
    args = parser.parse_args()

    database_url = resolve_database_url(args.database_url)
    try:
        engine = create_database_engine(database_url)
    except ModuleNotFoundError as error:
        raise SystemExit(f"Не установлен драйвер БД: {error.name}.") from error

    print("Запрашиваю организации СПО...")
    try:
        orgs = fetch_organizations(args.org_page_size)
        print(f"Организаций: {len(orgs)}")

        print("Запрашиваю специальности с количеством мест...")
        specs = fetch_specialties(args.page_size)
    except RuntimeError as error:
        raise SystemExit(str(error)) from error
    print(f"Записей программ: {len(specs)}")

    meta = {
        "source": "https://www.gosuslugi.ru/sponavigator/organizations",
        "api_organizations": API_HOST + SPO_ORGS_PATH,
        "api_specialties": API_HOST + SPO_SPECS_PATH,
        "parsed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "organizations": len(orgs),
        "programs_raw": len(specs),
        "code_meanings": "сверены с подписями карточек на портале (очная/заочная/очно-заочная, после 9/11 класса)",
    }

    try:
        stats = build_database(engine, orgs, specs, meta)
    except OperationalError as error:
        raise SystemExit(
            f"Не удалось подключиться к PostgreSQL: {database_error_message(error)}"
        ) from error
    except SQLAlchemyError as error:
        raise SystemExit(f"Ошибка записи в PostgreSQL: {database_error_message(error)}") from error
    finally:
        engine.dispose()

    print(f"\nГотово: {SPO_DB_SCHEMA} в PostgreSQL")
    print(f"  организаций записано за прогон: {stats.pop('_organizations_upserted')}")
    print(f"  связей за прогон: {stats.pop('_links')}")
    print(f"  пропущено записей: {stats.pop('_skipped')}")
    for key, value in stats.items():
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
