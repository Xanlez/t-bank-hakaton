#!/usr/bin/env python3
"""Выгрузка вузов и их образовательных программ с Госуслуг (vuznavigator).

Данные берутся из открытых JSON-эндпоинтов, которые использует браузер:
  список        POST /api/vuz-navigator/public/v1/<ГОД>/find-organizations?page=&size=
  карточка      GET  /api/vuz-navigator/public/v1/<ГОД>/organization/<id>
  программы     POST /api/vuz-navigator/public/v1/<ГОД>/educational-programs/items?page=&size=
                тело: {"educationLevelsIds": [], "oksoCodes": [], "educationFormsIds": [],
                       "subjectsEgeIds": [], "orgId": <id>}
  календарь     POST /api/vuz-navigator/public/v1/<ГОД>/admission_events?page=&size=
                тело: {"orgId": <id>}
  ссылки        GET  /api/vuz-navigator/public/v1/<ГОД>/organization-useful-links/<id>

``educational-programs/items`` отдаёт по каждому предложению вуза специальность ОКСО,
направления подготовки, конкретные программы, форму обучения, тип мест, количество
мест и стоимость обучения за год — это и есть «специальности и цены» витрины.

Запись идёт через SQLAlchemy в схему ``vuznavigator`` той же базы, что и
остальные сервисы: подключение берётся из ``PARSER_DATABASE_URL`` или
``DATABASE_URL`` (см. backend/db/session.py). Повторный запуск обновляет
существующие записи по естественным ключам и не создаёт дублей.

Схема (3НФ, справочники + связи M:N):
  meta                          — параметры выгрузки
  countries                     — страны
  regions                       — регионы, FK -> countries
  cities                        — города, UNIQUE(name, region_id), FK -> regions
  websites                      — сайты, UNIQUE(url)
  education_levels              — справочник уровней образования
  organizations                 — вузы/филиалы, FK -> cities, websites, self
  organization_education_levels — M:N организация <-> уровень образования
  specialties                   — укрупнённые специальности ОКСО, UNIQUE(code)
  directions                    — направления подготовки, FK -> specialties
  education_forms               — формы обучения (очная, заочная, очно-заочная)
  place_types                   — типы мест (КЦП, квоты, платные)
  program_variants              — конкретные образовательные программы
  programs                      — предложения вуза: специальность + форма + места + цена
  program_directions            — M:N программа <-> направление подготовки
  program_variants_link         — M:N программа <-> вариант программы
  admission_events              — этапы приёмной кампании вуза
  organization_links            — полезные ссылки карточки вуза

Запуск из корня проекта:
    python -m backend.services.gosuslugi_parsers.build_vuznavigator
    python -m backend.services.gosuslugi_parsers.build_vuznavigator --year 2026 --workers 12
    python -m backend.services.gosuslugi_parsers.build_vuznavigator --no-programs --no-events
    python -m backend.services.gosuslugi_parsers.build_vuznavigator --json ""  # без JSON-выгрузки
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema

from ...db.session import create_database_engine
from .config import (
    ADMISSION_EVENT_PAGE_SIZE,
    ADMISSION_EVENTS_PATH,
    ADVISORY_LOCK_KEY,
    API_HOST,
    CARD_PATH,
    CARD_URL,
    DB_SCHEMA,
    DEFAULT_JSON,
    FILTERS,
    FLAGS,
    HEADERS,
    LEVEL_ORDER,
    LIST_PATH,
    PROGRAM_FILTER,
    PROGRAM_PAGE_SIZE,
    PROGRAMS_PATH,
    USEFUL_LINKS_PATH,
    USEFUL_LINKS_SKIP,
)
from .db_utils import (
    chunked,
    database_error_message,
    ensure_id,
    resolve_database_url,
    upsert_rows,
)
from .models import (
    AdmissionEvent,
    Base,
    City,
    Country,
    Direction,
    EducationForm,
    EducationLevel,
    Meta,
    Organization,
    OrganizationLink,
    PlaceType,
    Program,
    ProgramVariant,
    Region,
    Specialty,
    Website,
    organization_education_levels,
    program_directions,
    program_variants_link,
)
from .schemas import VUZ_VIEW_NAMES, VUZ_VIEWS

# --------------------------------------------------------------------------- API


def _get_json(url: str, data: bytes | None = None, retries: int = 4) -> object:
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, data=data, headers=HEADERS, method="POST" if data else "GET")
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise
            if e.code in (429, 500, 502, 503, 504):
                last_error = RuntimeError(f"HTTP {e.code}")
            else:
                raise RuntimeError(f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:200]}") from e
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            last_error = e
        time.sleep(2 ** attempt)
    raise RuntimeError(f"Не удалось получить {url}: {last_error}")


def fetch_list(year: int, size: int) -> list[dict]:
    by_id: dict[int, dict] = {}
    page = 0
    while True:
        url = API_HOST + LIST_PATH.format(year=year) + f"?page={page}&size={size}"
        payload = _get_json(url, json.dumps(FILTERS, ensure_ascii=False).encode("utf-8"))
        batch = payload.get("content") if isinstance(payload, dict) else []
        batch = batch or []
        if not batch:
            break
        for item in batch:
            org_id = item.get("organizationId")
            if org_id is None:
                continue
            by_id[org_id] = item
        print(f"  список, страница {page}: +{len(batch)} (всего {len(by_id)})")
        if len(batch) < size:
            break
        page += 1
    return list(by_id.values())


def fetch_card(year: int, org_id: int) -> dict | None:
    try:
        return _get_json(API_HOST + CARD_PATH.format(year=year, org_id=org_id), retries=3)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    except RuntimeError:
        return None


def fetch_cards(year: int, ids: list[int], workers: int) -> dict[int, dict]:
    return _fetch_parallel(ids, lambda org_id: fetch_card(year, org_id), workers, "карточки")


def _fetch_parallel(ids: list[int], fetch, workers: int, label: str) -> dict[int, object]:
    """Загружает по каждому id отдельно, переживая ошибки отдельных вузов."""
    results: dict[int, object] = {}
    missing = 0
    done = 0
    total = len(ids)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fetch, item): item for item in ids}
        for fut in as_completed(futures):
            org_id = futures[fut]
            try:
                value = fut.result()
            except Exception:  # noqa: BLE001
                value = None
            done += 1
            if value:
                results[org_id] = value
            else:
                missing += 1
            if done % 200 == 0 or done == total:
                print(f"  {label}: {done}/{total} (получено {len(results)}, без данных {missing})")
    return results


def fetch_programs(year: int, org_id: int, size: int) -> list[dict]:
    rows: dict[int, dict] = {}
    page = 0
    while True:
        url = API_HOST + PROGRAMS_PATH.format(year=year) + f"?page={page}&size={size}"
        payload = dict(PROGRAM_FILTER, orgId=org_id)
        try:
            batch = _get_json(url, json.dumps(payload, ensure_ascii=False).encode("utf-8"), retries=3)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                break
            raise
        except RuntimeError:
            break
        if not isinstance(batch, list) or not batch:
            break
        for item in batch:
            program_id = item.get("id")
            if program_id is not None:
                rows[program_id] = item
        if len(batch) < size:
            break
        page += 1
    return list(rows.values())


def fetch_admission_events(year: int, org_id: int, size: int) -> list[dict]:
    rows: dict[int, dict] = {}
    page = 0
    while True:
        url = API_HOST + ADMISSION_EVENTS_PATH.format(year=year) + f"?page={page}&size={size}"
        try:
            batch = _get_json(url, json.dumps({"orgId": org_id}).encode("utf-8"), retries=3)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                break
            raise
        except RuntimeError:
            break
        if not isinstance(batch, list) or not batch:
            break
        for event in batch:
            event_id = event.get("id")
            if event_id is not None:
                event = dict(event, __org_id=org_id)
                rows[event_id] = event
        if len(batch) < size:
            break
        page += 1
    return list(rows.values())


def fetch_useful_links(year: int, org_id: int) -> dict | None:
    try:
        payload = _get_json(
            API_HOST + USEFUL_LINKS_PATH.format(year=year, org_id=org_id), retries=3
        )
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    except RuntimeError:
        return None
    return payload if isinstance(payload, dict) else None


def fetch_programs_many(year: int, ids: list[int], workers: int, size: int) -> dict[int, list[dict]]:
    return _fetch_parallel(
        ids, lambda org_id: fetch_programs(year, org_id, size), workers, "программы"
    )


def fetch_events_many(year: int, ids: list[int], workers: int, size: int) -> dict[int, list[dict]]:
    return _fetch_parallel(
        ids, lambda org_id: fetch_admission_events(year, org_id, size), workers, "календарь приёма"
    )


def fetch_links_many(year: int, ids: list[int], workers: int) -> dict[int, dict]:
    return _fetch_parallel(
        ids, lambda org_id: fetch_useful_links(year, org_id), workers, "полезные ссылки"
    )


# ------------------------------------------------------------------- normalize


def clean_text(value) -> str | None:
    if value is None:
        return None
    value = re.sub(r"\s+", " ", str(value).replace("\xa0", " ")).strip()
    return value or None


def clean_city(value) -> str | None:
    value = clean_text(value)
    if not value:
        return None
    value = re.sub(r"^(?:г\.?\s*|город\s+)", "", value, flags=re.IGNORECASE).strip()
    return value or None


def clean_url(value) -> str | None:
    value = clean_text(value)
    if not value:
        return None
    if value.startswith(("http://", "https://")):
        return value
    if value.startswith("//"):
        return "https:" + value
    return "https://" + value.lstrip("/")


def clean_email(value) -> str | None:
    value = clean_text(value)
    return value.lower() if value else None


def clean_int(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(re.sub(r"\s+", "", str(value)))
    except (TypeError, ValueError):
        return None


def to_bool(value) -> bool | None:
    if value is None:
        return None
    return bool(value)


def to_money(value) -> Decimal | None:
    if value is None or value == "":
        return None
    text = str(value).replace("\xa0", "").replace(" ", "").replace(",", ".")
    try:
        return Decimal(text).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def parse_datetime(value) -> datetime | None:
    text = clean_text(value)
    if not text:
        return None
    text = text.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def level_sort(name: str) -> int:
    return LEVEL_ORDER.index(name) if name in LEVEL_ORDER else len(LEVEL_ORDER)


# --------------------------------------------------------------------- loading


def load_dimensions(session: Session, items: list[dict], cards: dict[int, dict]) -> dict:
    countries: dict[str, int] = {}
    regions: dict[str, int] = {}
    cities: dict[tuple[str, int], int] = {}
    websites: dict[str, int] = {}
    levels: dict[str, int] = {}

    org_rows: list[dict] = []
    level_links: list[dict] = []
    pending_parents: list[tuple[int, int]] = []

    for item in items:
        org_id = item["organizationId"]
        card = cards.get(org_id) or {}

        country_name = clean_text(item.get("countryName") or card.get("countryName"))
        region_name = clean_text(item.get("regionName") or card.get("regionName"))
        city_name = clean_city(card.get("city") or item.get("city"))

        country_id = None
        if country_name:
            if country_name not in countries:
                countries[country_name] = ensure_id(session, Country, {"name": country_name}, ["name"])
            country_id = countries[country_name]

        city_id = None
        if region_name and country_id:
            if region_name not in regions:
                regions[region_name] = ensure_id(
                    session,
                    Region,
                    {"name": region_name, "country_id": country_id},
                    ["name"],
                    refresh=["country_id"],
                )
            region_id = regions[region_name]
            if city_name:
                key = (city_name, region_id)
                if key not in cities:
                    cities[key] = ensure_id(
                        session,
                        City,
                        {"name": city_name, "region_id": region_id},
                        ["name", "region_id"],
                    )
                city_id = cities[key]

        site = clean_url(card.get("site"))
        website_id = None
        if site:
            if site not in websites:
                websites[site] = ensure_id(session, Website, {"url": site}, ["url"])
            website_id = websites[site]

        for level_name in card.get("educationLevelsList") or []:
            level_name = clean_text(level_name)
            if not level_name:
                continue
            if level_name not in levels:
                levels[level_name] = ensure_id(
                    session,
                    EducationLevel,
                    {"name": level_name, "sort_order": level_sort(level_name)},
                    ["name"],
                    refresh=["sort_order"],
                )
            level_links.append({"organization_id": org_id, "education_level_id": levels[level_name]})

        parent_id = card.get("parentOrgId") or 0
        if parent_id and parent_id != org_id:
            pending_parents.append((org_id, parent_id))

        flags = {flag: bool(item.get(flag)) for flag in FLAGS}
        org_rows.append({
            "id": org_id,
            "name": clean_text(item.get("humanReadableTitle"))
            or clean_text(item.get("shortTitle"))
            or f"Организация {org_id}",
            "short_title": clean_text(item.get("shortTitle")),
            "full_title": clean_text(item.get("fullTitle")),
            "city_id": city_id,
            "website_id": website_id,
            "email": clean_email(card.get("email")),
            "phone": clean_text(card.get("phone")),
            "address": clean_text(card.get("address")),
            "is_branch": bool(item.get("filial")),
            "is_state": None if item.get("state") is None else bool(item.get("state")),
            "parent_org_id": None,
            "hostel_capacity": clean_int(card.get("hostelCapacity")),
            "hostel": flags["hostel"],
            "military_department": flags["militaryDepartment"],
            "internship": flags["internship"],
            "scientific_laboratory": flags["scientificLaboratory"],
            "special_scholarships": flags["specialScholarships"],
            "partner_projects": flags["partnerProjects"],
            "necessary_equipment": flags["haveNecessaryEquipment"],
            "practice_employers": flags["havePracticEmpliyers"],
            "additional_qualifications": flags["haveAdditionalQualifications"],
            "financial_social_support": flags["haveFinancialSocialSupport"],
            "club_association": flags["haveClubAssociation"],
            "card_url": CARD_URL.format(org_id=org_id),
        })

    return {
        "org_rows": org_rows,
        "level_links": level_links,
        "pending_parents": pending_parents,
        "levels": levels,
    }


def upsert_organizations(session: Session, org_rows: list[dict]) -> int:
    return upsert_rows(session, Organization, org_rows, ["id"])


def link_parents(session: Session, pending_parents: list[tuple[int, int]], org_ids: set[int]) -> int:
    if not pending_parents:
        return 0
    known = org_ids | set(session.execute(select(Organization.id)).scalars())
    linked = 0
    for org_id, parent_id in pending_parents:
        if parent_id in known:
            session.execute(
                update(Organization).where(Organization.id == org_id).values(parent_org_id=parent_id)
            )
            linked += 1
    return linked


def sync_education_links(session: Session, level_links: list[dict], org_ids: list[int]) -> int:
    if not org_ids:
        return 0
    for chunk in chunked(org_ids):
        session.execute(
            delete(organization_education_levels).where(
                organization_education_levels.c.organization_id.in_(chunk)
            )
        )
    unique_links = list({
        (link["organization_id"], link["education_level_id"]): link for link in level_links
    }.values())
    if unique_links:
        session.execute(pg_insert(organization_education_levels), unique_links)
    return len(unique_links)


def write_meta(session: Session, meta: dict) -> None:
    rows = [{"key": key, "value": str(value)} for key, value in meta.items()]
    upsert_rows(session, Meta, rows, ["key"], update_columns=["value"])


# ------------------------------------------------------- специальности и цены


def new_caches(levels: dict[str, int] | None = None) -> dict:
    return {
        "levels": levels if levels is not None else {},
        "level_by_code": {},
        "specialties": {},
        "directions": {},
        "forms": set(),
        "places": set(),
    }


def sync_program_dictionaries(session: Session, programs: list[dict], caches: dict) -> None:
    """Справочники форм обучения и типов мест — коды вернутся в program/event."""
    forms: dict[int, str] = {}
    places: dict[int, str] = {}
    for program in programs:
        form_id = clean_int(program.get("educationFormId"))
        form_name = clean_text(program.get("educationFormName"))
        if form_id is not None and form_name:
            forms[form_id] = form_name
        place_id = clean_int(program.get("placeTypeId"))
        place_name = clean_text(program.get("placeTypeName"))
        if place_id is not None and place_name:
            places[place_id] = place_name

    if forms:
        upsert_rows(
            session,
            EducationForm,
            [{"id": key, "name": value} for key, value in sorted(forms.items())],
            ["id"],
            update_columns=["name"],
        )
        caches["forms"].update(forms)
    if places:
        upsert_rows(
            session,
            PlaceType,
            [{"id": key, "name": value} for key, value in sorted(places.items())],
            ["id"],
            update_columns=["name"],
        )
        caches["places"].update(places)


def _specialty_id(session: Session, caches: dict, program: dict) -> int | None:
    code = clean_text(program.get("oksoCode"))
    if not code:
        return None
    if code not in caches["specialties"]:
        caches["specialties"][code] = ensure_id(
            session,
            Specialty,
            {
                "code": code,
                "name": clean_text(program.get("oksoName")) or code,
                "okso_id": clean_int(program.get("oksoId")),
            },
            ["code"],
            refresh=["name", "okso_id"],
        )
    return caches["specialties"][code]


def _level_id(session: Session, caches: dict, program: dict) -> int | None:
    name = clean_text(program.get("educationLevelName"))
    code = clean_int(program.get("educationLevelId"))
    if not name:
        return None
    if name not in caches["levels"]:
        caches["levels"][name] = ensure_id(
            session,
            EducationLevel,
            {"name": name, "sort_order": level_sort(name)},
            ["name"],
            refresh=["sort_order"],
        )
    level_id = caches["levels"][name]
    if code is not None:
        caches["level_by_code"][code] = level_id
    return level_id


def _direction_id(session: Session, caches: dict, direction: dict, specialty_id: int | None) -> int | None:
    code = clean_text(direction.get("code"))
    if not code:
        return None
    if code not in caches["directions"]:
        caches["directions"][code] = ensure_id(
            session,
            Direction,
            {
                "code": code,
                "name": clean_text(direction.get("name")) or code,
                "gos_id": clean_int(direction.get("id")),
                "specialty_id": specialty_id,
            },
            ["code"],
            refresh=["name", "gos_id", "specialty_id"],
        )
    return caches["directions"][code]


def sync_programs(
    session: Session,
    programs: list[dict],
    known_org_ids: set[int],
    caches: dict,
) -> tuple[
    int,
    list[int],
    int,
    dict[int, dict],
    list[tuple[int, int]],
    list[tuple[int, int]],
]:
    """Пишет предложения вузов, направления и варианты программ.

    Возвращает (строк программ, id для перезаписи связей, пропущено,
    варианты, связи с направлениями, связи с вариантами).
    """
    rows: list[dict] = []
    direction_links: list[tuple[int, int]] = []
    variant_links: list[tuple[int, int]] = []
    variants: dict[int, dict] = {}
    skipped = 0

    for program in programs:
        program_id = clean_int(program.get("id"))
        org_id = clean_int(program.get("organizationId"))
        if program_id is None or org_id is None or org_id not in known_org_ids:
            skipped += 1
            continue

        specialty_id = _specialty_id(session, caches, program)
        level_id = _level_id(session, caches, program)
        form_id = clean_int(program.get("educationFormId"))
        place_id = clean_int(program.get("placeTypeId"))
        if form_id not in caches["forms"]:
            form_id = None
        if place_id not in caches["places"]:
            place_id = None

        for direction in program.get("directions") or []:
            direction_id = _direction_id(session, caches, direction, specialty_id)
            if direction_id is not None:
                direction_links.append((program_id, direction_id))

        for variant in program.get("programs") or []:
            variant_id = clean_int(variant.get("id"))
            variant_name = clean_text(variant.get("name"))
            if variant_id is None or not variant_name:
                continue
            variants[variant_id] = {
                "id": variant_id,
                "name": variant_name,
                "study_duration": clean_int(variant.get("studyDuration")),
            }
            variant_links.append((program_id, variant_id))

        rows.append({
            "id": program_id,
            "organization_id": org_id,
            "specialty_id": specialty_id,
            "education_level_id": level_id,
            "education_form_id": form_id,
            "place_type_id": place_id,
            "number_places": clean_int(program.get("numberPlaces")),
            "cost_of_study": to_money(program.get("costOfStudy")),
            "cost_of_study_foreigner": to_money(program.get("costOfStudyForeigner")),
            "stage_admission_id": clean_int(program.get("stageAdmissionId")),
            "attaching_portfolio": to_bool(program.get("attachingPortfolio")),
            "medical_examination": to_bool(program.get("medicalExamination")),
            "for_foreigners": to_bool(program.get("forForeigners")),
            "only_for_vo": to_bool(program.get("onlyForVo")),
            "only_for_spo": to_bool(program.get("onlyForSpo")),
            "second_education_arts": to_bool(program.get("secondEducationArts")),
            "approved_foiv": to_bool(program.get("approvedFoiv")),
            "data_science": to_bool(program.get("ds")),
            "top_data_science": to_bool(program.get("topDs")),
            "top_data_science_star": to_bool(program.get("topDsStar")),
        })

    upsert_rows(session, Program, rows, ["id"])
    if variants:
        upsert_rows(session, ProgramVariant, list(variants.values()), ["id"])

    return len(rows), [row["id"] for row in rows], skipped, variants, direction_links, variant_links


def sync_program_links(
    session: Session,
    program_ids: list[int],
    direction_links: list[tuple[int, int]],
    variant_links: list[tuple[int, int]],
) -> int:
    if not program_ids:
        return 0
    for chunk in chunked(program_ids):
        session.execute(
            delete(program_directions).where(program_directions.c.program_id.in_(chunk))
        )
        session.execute(
            delete(program_variants_link).where(program_variants_link.c.program_id.in_(chunk))
        )

    direction_rows = [
        {"program_id": program_id, "direction_id": direction_id}
        for program_id, direction_id in dict.fromkeys(direction_links)
    ]
    variant_rows = [
        {"program_id": program_id, "variant_id": variant_id}
        for program_id, variant_id in dict.fromkeys(variant_links)
    ]
    if direction_rows:
        session.execute(pg_insert(program_directions), direction_rows)
    if variant_rows:
        session.execute(pg_insert(program_variants_link), variant_rows)
    return len(direction_rows) + len(variant_rows)


def sync_admission_events(
    session: Session, events: list[dict], known_org_ids: set[int], caches: dict
) -> int:
    rows: list[dict] = []
    for event in events:
        event_id = clean_int(event.get("id"))
        org_id = clean_int(event.get("__org_id"))
        if event_id is None or org_id is None or org_id not in known_org_ids:
            continue
        level_code = clean_int(event.get("educationLevelId"))
        form_id = clean_int(event.get("educationForm"))
        place_id = clean_int(event.get("placeType"))
        rows.append({
            "id": event_id,
            "organization_id": org_id,
            "education_level_id": caches["level_by_code"].get(level_code),
            "education_form_id": form_id if form_id in caches["forms"] else None,
            "place_type_id": place_id if place_id in caches["places"] else None,
            "start_event": parse_datetime(event.get("startEventLocal") or event.get("startEvent")),
            "end_event": parse_datetime(event.get("endEventLocal") or event.get("endEvent")),
            "stage_admission_id": clean_int(event.get("idStagesAdmission")),
            "stage_admission_name": clean_text(event.get("stagesAdmissionName")),
        })
    return upsert_rows(session, AdmissionEvent, rows, ["id"])


def sync_useful_links(
    session: Session, links: dict[int, dict], known_org_ids: set[int]
) -> int:
    org_ids = [org_id for org_id in links if org_id in known_org_ids]
    if not org_ids:
        return 0
    for chunk in chunked(org_ids):
        session.execute(
            delete(OrganizationLink).where(OrganizationLink.organization_id.in_(chunk))
        )

    rows: list[dict] = []
    for org_id in org_ids:
        for key, value in links[org_id].items():
            if key in USEFUL_LINKS_SKIP or not isinstance(value, str):
                continue
            url = clean_url(value)
            if not url or url == "https://":
                continue
            rows.append({"organization_id": org_id, "key": key, "url": url})
    if rows:
        session.execute(pg_insert(OrganizationLink), rows)
    return len(rows)


# ------------------------------------------------------------------- выгрузка


def _rename_legacy_program_columns(conn) -> None:
    """Переименовывает рабочие имена флагов в прежних выгрузках схемы."""
    legacy = {
        "in_demand": "data_science",
        "top_in_demand": "top_data_science",
        "top_in_demand_star": "top_data_science_star",
    }
    existing = set(
        conn.exec_driver_sql(
            "SELECT column_name FROM information_schema.columns "
            f"WHERE table_schema = '{DB_SCHEMA}' AND table_name = 'programs'"
        ).scalars()
    )
    for old, new in legacy.items():
        if old in existing and new not in existing:
            conn.exec_driver_sql(
                f"ALTER TABLE {DB_SCHEMA}.programs RENAME COLUMN {old} TO {new}"
            )


def build_schema(engine) -> None:
    with engine.begin() as conn:
        conn.execute(select(func.pg_advisory_xact_lock(ADVISORY_LOCK_KEY)))
        conn.execute(CreateSchema(DB_SCHEMA, if_not_exists=True))
        Base.metadata.create_all(conn)
        _rename_legacy_program_columns(conn)
        # CREATE OR REPLACE VIEW не умеет переименовывать колонки, поэтому
        # представления пересоздаются целиком.
        for name in VUZ_VIEW_NAMES:
            conn.exec_driver_sql(f"DROP VIEW IF EXISTS {DB_SCHEMA}.{name} CASCADE")
        for view in VUZ_VIEWS:
            conn.exec_driver_sql(view)


def build_database(
    engine,
    items: list[dict],
    cards: dict[int, dict],
    meta: dict,
    *,
    year: int,
    workers: int,
    program_page_size: int,
    event_page_size: int,
    with_programs: bool,
    with_events: bool,
    with_links: bool,
    org_chunk: int = 40,
    program_export: list[dict] | None = None,
) -> dict:
    build_schema(engine)

    with Session(engine) as session, session.begin():
        loaded = load_dimensions(session, items, cards)
        upserted = upsert_organizations(session, loaded["org_rows"])
        org_ids = [row["id"] for row in loaded["org_rows"]]
        link_parents(session, loaded["pending_parents"], set(org_ids))
        links = sync_education_links(session, loaded["level_links"], org_ids)
        caches = new_caches(loaded["levels"])

    known_org_ids = set(org_ids)
    counters = {
        "programs": 0,
        "programs_skipped": 0,
        "program_links": 0,
        "variants": 0,
        "events": 0,
        "useful_links": 0,
        "orgs_with_programs": 0,
    }

    for offset, chunk in enumerate(chunked(org_ids, org_chunk)):
        if offset:
            print(f"Обработано вузов: {offset * org_chunk}/{len(org_ids)}", flush=True)
        programs_by_org: dict[int, list[dict]] = {}
        if with_programs:
            programs_by_org = fetch_programs_many(year, chunk, workers, program_page_size)  # type: ignore[assignment]
        events_by_org: dict[int, list[dict]] = {}
        if with_events:
            events_by_org = fetch_events_many(year, chunk, workers, event_page_size)  # type: ignore[assignment]
        links_by_org: dict[int, dict] = {}
        if with_links:
            links_by_org = fetch_links_many(year, chunk, workers)  # type: ignore[assignment]

        programs_raw: list[dict] = []
        for values in programs_by_org.values():
            programs_raw.extend(values)
        if program_export is not None:
            program_export.extend(compact_program(program) for program in programs_raw)
        events_raw: list[dict] = []
        for values in events_by_org.values():
            events_raw.extend(values)

        if not programs_raw and not events_raw and not links_by_org:
            continue

        with Session(engine) as session, session.begin():
            written = 0
            link_count = 0
            skipped = 0
            variants: dict[int, dict] = {}
            if programs_raw:
                sync_program_dictionaries(session, programs_raw, caches)
                written, program_ids, skipped, variants, direction_links, variant_links = sync_programs(
                    session, programs_raw, known_org_ids, caches
                )
                link_count = sync_program_links(
                    session, program_ids, direction_links, variant_links
                )
            events_written = sync_admission_events(session, events_raw, known_org_ids, caches)
            useful_written = sync_useful_links(session, links_by_org, known_org_ids)

        counters["programs"] += written
        counters["programs_skipped"] += skipped
        counters["program_links"] += link_count
        counters["variants"] += len(variants)
        counters["events"] += events_written
        counters["useful_links"] += useful_written
        counters["orgs_with_programs"] += sum(1 for value in programs_by_org.values() if value)

    print(f"Обработано вузов: {len(org_ids)}/{len(org_ids)}", flush=True)
    with Session(engine) as session, session.begin():
        write_meta(session, meta)
        stats = {
            "организаций": session.scalar(select(func.count()).select_from(Organization)),
            "вузов": session.scalar(
                select(func.count()).select_from(Organization).where(Organization.is_branch.is_(False))
            ),
            "филиалов": session.scalar(
                select(func.count()).select_from(Organization).where(Organization.is_branch.is_(True))
            ),
            "регионов": session.scalar(select(func.count()).select_from(Region)),
            "городов": session.scalar(select(func.count()).select_from(City)),
            "сайтов": session.scalar(select(func.count()).select_from(Website)),
            "уровней образования": session.scalar(select(func.count()).select_from(EducationLevel)),
            "связей вуз-уровень": session.scalar(
                select(func.count()).select_from(organization_education_levels)
            ),
            "специальностей": session.scalar(select(func.count()).select_from(Specialty)),
            "направлений": session.scalar(select(func.count()).select_from(Direction)),
            "программ": session.scalar(select(func.count()).select_from(Program)),
            "программ с ценой": session.scalar(
                select(func.count()).select_from(Program).where(Program.cost_of_study > 0)
            ),
            "вариантов программ": session.scalar(
                select(func.count()).select_from(ProgramVariant)
            ),
            "связей программа-направление": session.scalar(
                select(func.count()).select_from(program_directions)
            ),
            "этапов приёма": session.scalar(select(func.count()).select_from(AdmissionEvent)),
            "полезных ссылок": session.scalar(select(func.count()).select_from(OrganizationLink)),
            "мест всего": session.scalar(
                select(func.coalesce(func.sum(Program.number_places), 0))
            ),
            "средняя цена за год": session.scalar(
                select(func.round(func.avg(Program.cost_of_study), 0)).where(
                    Program.cost_of_study > 0
                )
            ),
        }
    stats["_upserted"] = upserted
    stats["_links"] = links
    stats["_counters"] = counters
    return stats


def export_json(path: Path, items: list[dict], cards: dict[int, dict], meta: dict) -> None:
    records = []
    for item in items:
        card = cards.get(item["organizationId"]) or {}
        records.append({
            "id": item["organizationId"],
            "name": clean_text(item.get("humanReadableTitle"))
            or clean_text(item.get("shortTitle"))
            or f"Организация {item['organizationId']}",
            "short_title": clean_text(item.get("shortTitle")),
            "full_title": clean_text(item.get("fullTitle")),
            "site": clean_url(card.get("site")),
            "email": clean_email(card.get("email")),
            "phone": clean_text(card.get("phone")),
            "address": clean_text(card.get("address")),
            "city": clean_city(card.get("city") or item.get("city")),
            "region": clean_text(item.get("regionName") or card.get("regionName")),
            "country": clean_text(item.get("countryName") or card.get("countryName")),
            "is_branch": item.get("filial"),
            "is_state": item.get("state"),
            "has_hostel": item.get("hostel"),
            "hostel_capacity": card.get("hostelCapacity"),
            "education_levels": card.get("educationLevelsList"),
            "card_url": CARD_URL.format(org_id=item["organizationId"]),
        })
    records.sort(key=lambda record: ((record["name"] or "").lower(), record["id"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "universities": records}, f, ensure_ascii=False, indent=2)


def compact_program(program: dict) -> dict:
    """Компактная запись программы для JSON-выгрузки."""
    cost = to_money(program.get("costOfStudy"))
    cost_foreigner = to_money(program.get("costOfStudyForeigner"))
    return {
        "id": program.get("id"),
        "organization_id": program.get("organizationId"),
        "organization": clean_text(program.get("humanReadableTitle")),
        "region": clean_text(program.get("regionName")),
        "city": clean_city(program.get("city")),
        "specialty_code": clean_text(program.get("oksoCode")),
        "specialty": clean_text(program.get("oksoName")),
        "level": clean_text(program.get("educationLevelName")),
        "education_form": clean_text(program.get("educationFormName")),
        "place_type": clean_text(program.get("placeTypeName")),
        "number_places": clean_int(program.get("numberPlaces")),
        "cost_of_study": float(cost) if cost is not None else None,
        "cost_of_study_foreigner": float(cost_foreigner) if cost_foreigner is not None else None,
        "directions": [
            f"{clean_text(d.get('code')) or ''} {clean_text(d.get('name')) or ''}".strip()
            for d in program.get("directions") or []
        ],
        "programs": [
            {
                "id": variant.get("id"),
                "name": clean_text(variant.get("name")),
                "study_duration": clean_int(variant.get("studyDuration")),
            }
            for variant in program.get("programs") or []
        ],
    }


def export_programs_json(path: Path, records: list[dict]) -> None:
    """Плоская выгрузка специальностей и цен по вузам."""
    records.sort(key=lambda record: (
        record["organization_id"] or 0,
        record["specialty_code"] or "",
        record["id"] or 0,
    ))
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Вузы, специальности и цены Госуслуг -> PostgreSQL (схема vuznavigator)."
    )
    parser.add_argument("--year", type=int, default=2026, help="год приёмной кампании (по умолчанию 2026)")
    parser.add_argument("--size", type=int, default=500, help="размер страницы списка")
    parser.add_argument("--workers", type=int, default=10, help="потоков для карточек и программ")
    parser.add_argument(
        "--program-page-size",
        type=int,
        default=PROGRAM_PAGE_SIZE,
        help="размер страницы образовательных программ",
    )
    parser.add_argument(
        "--event-page-size",
        type=int,
        default=ADMISSION_EVENT_PAGE_SIZE,
        help="размер страницы календаря приёма",
    )
    parser.add_argument("--no-programs", action="store_true", help="не загружать специальности и цены")
    parser.add_argument("--no-events", action="store_true", help="не загружать календарь приёма")
    parser.add_argument("--no-links", action="store_true", help="не загружать полезные ссылки карточки")
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="обработать только первые N вузов из списка (0 — все)",
    )
    parser.add_argument(
        "--database-url",
        default=os.getenv("PARSER_DATABASE_URL") or None,
        help="строка подключения; по умолчанию DATABASE_URL из окружения",
    )
    parser.add_argument(
        "--json",
        default=str(DEFAULT_JSON),
        help="файл плоского JSON ('' — не писать)",
    )
    parser.add_argument(
        "--json-programs",
        default="",
        help="файл JSON с программами и ценами ('' — не писать)",
    )
    parser.add_argument("--no-json", action="store_true", help="не писать JSON-выгрузку")
    args = parser.parse_args()
    if args.no_json:
        args.json = ""

    database_url = resolve_database_url(args.database_url)
    try:
        engine = create_database_engine(database_url)
    except ModuleNotFoundError as error:
        raise SystemExit(f"Не установлен драйвер БД: {error.name}.") from error

    print(f"Запрашиваю список вузов за {args.year} год...")
    try:
        items = fetch_list(args.year, args.size)
    except RuntimeError as error:
        raise SystemExit(str(error)) from error
    if not items:
        print("Список пуст.", file=sys.stderr)
        return 1
    if args.limit:
        items = sorted(items, key=lambda item: item["organizationId"])[: args.limit]
    print(f"Вузов в списке: {len(items)}")

    print(f"Запрашиваю карточки ({args.workers} потоков)...")
    cards = fetch_cards(args.year, [item["organizationId"] for item in items], args.workers)

    meta = {
        "source": "https://www.gosuslugi.ru/vuznavigator/universities",
        "api_list": API_HOST + LIST_PATH.format(year=args.year),
        "api_card": API_HOST + CARD_PATH.format(year=args.year, org_id="<id>"),
        "api_programs": API_HOST + PROGRAMS_PATH.format(year=args.year),
        "api_admission_events": API_HOST + ADMISSION_EVENTS_PATH.format(year=args.year),
        "api_useful_links": API_HOST + USEFUL_LINKS_PATH.format(year=args.year, org_id="<id>"),
        "year": args.year,
        "parsed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "organizations": len(items),
        "with_card": len(cards),
        "with_programs": not args.no_programs,
        "with_events": not args.no_events,
        "with_links": not args.no_links,
        "prices": "costOfStudy и costOfStudyForeigner — стоимость обучения за год, рубли",
    }

    program_records: list[dict] | None = [] if args.json_programs else None

    try:
        stats = build_database(
            engine,
            items,
            cards,
            meta,
            year=args.year,
            workers=args.workers,
            program_page_size=args.program_page_size,
            event_page_size=args.event_page_size,
            with_programs=not args.no_programs,
            with_events=not args.no_events,
            with_links=not args.no_links,
            program_export=program_records,
        )
    except OperationalError as error:
        raise SystemExit(
            f"Не удалось подключиться к PostgreSQL: {database_error_message(error)}"
        ) from error
    except SQLAlchemyError as error:
        raise SystemExit(f"Ошибка записи в PostgreSQL: {database_error_message(error)}") from error
    finally:
        engine.dispose()

    if args.json:
        export_json(Path(args.json), items, cards, meta)
    if args.json_programs and program_records is not None:
        export_programs_json(Path(args.json_programs), program_records)
        print(f"  записано программ в JSON: {len(program_records)}")

    print(f"\nГотово: {DB_SCHEMA} в PostgreSQL")
    print(f"  записано организаций за прогон: {stats.pop('_upserted')}")
    print(f"  связей вуз-уровень за прогон: {stats.pop('_links')}")
    counters = stats.pop("_counters")
    print(f"  записано программ за прогон: {counters['programs']}")
    print(f"  связей программы за прогон: {counters['program_links']}")
    print(f"  вариантов программ за прогон: {counters['variants']}")
    print(f"  этапов приёма за прогон: {counters['events']}")
    print(f"  полезных ссылок за прогон: {counters['useful_links']}")
    print(f"  вузов с программами за прогон: {counters['orgs_with_programs']}")
    if counters["programs_skipped"]:
        print(f"  пропущено программ без организации: {counters['programs_skipped']}")
    for key, value in stats.items():
        print(f"  {key}: {value}")
    if args.json:
        print(f"  {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
