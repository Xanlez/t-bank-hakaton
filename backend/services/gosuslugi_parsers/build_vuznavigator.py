#!/usr/bin/env python3
"""Выгрузка вузов с Госуслуг (vuznavigator) в PostgreSQL проекта.

Данные берутся из открытых JSON-эндпоинтов, которые использует браузер:
  список  POST /api/vuz-navigator/public/v1/<ГОД>/find-organizations?page=&size=
  карточка GET  /api/vuz-navigator/public/v1/<ГОД>/organization/<id>

Запись идёт через SQLAlchemy в схему ``vuznavigator`` той же базы, что и
остальные сервисы: подключение берётся из ``PARSER_DATABASE_URL`` или
``DATABASE_URL`` (см. backend/db/session.py). Повторный запуск обновляет
существующие записи по естественным ключам и не создаёт дублей.

Схема (3НФ, справочники + связь M:N для уровней образования):
  meta                          — параметры выгрузки
  countries                     — страны
  regions                       — регионы, FK -> countries
  cities                        — города, UNIQUE(name, region_id), FK -> regions
  websites                      — сайты, UNIQUE(url)
  education_levels              — справочник уровней образования
  organizations                 — вузы/филиалы, FK -> cities, websites, self
  organization_education_levels — M:N организация <-> уровень образования

Запуск из корня проекта:
    python -m backend.services.gosuslugi_parsers.build_vuznavigator
    python -m backend.services.gosuslugi_parsers.build_vuznavigator --year 2026 --workers 12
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
from pathlib import Path

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session
from sqlalchemy.schema import CreateSchema

from ...db.session import create_database_engine
from .config import (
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
)
from .db_utils import chunked, ensure_id, upsert_rows
from .models import (
    Base,
    City,
    Country,
    EducationLevel,
    Meta,
    Organization,
    Region,
    Website,
    organization_education_levels,
)

VIEW_ORGANIZATIONS_SQL = f"""
CREATE OR REPLACE VIEW {DB_SCHEMA}.v_organizations AS
SELECT
    o.id,
    o.name,
    o.short_title,
    o.full_title,
    c.name  AS city,
    r.name  AS region,
    co.name AS country,
    w.url   AS site,
    o.email,
    o.phone,
    o.address,
    o.is_branch,
    o.is_state,
    o.hostel,
    o.hostel_capacity,
    o.military_department,
    o.internship,
    o.scientific_laboratory,
    o.special_scholarships,
    o.partner_projects,
    o.necessary_equipment,
    o.practice_employers,
    o.additional_qualifications,
    o.financial_social_support,
    o.club_association,
    (SELECT string_agg(el.name, ', ' ORDER BY el.sort_order)
       FROM {DB_SCHEMA}.organization_education_levels l
       JOIN {DB_SCHEMA}.education_levels el ON el.id = l.education_level_id
      WHERE l.organization_id = o.id) AS education_levels,
    o.parent_org_id,
    p.name AS parent_name,
    o.card_url
FROM {DB_SCHEMA}.organizations o
LEFT JOIN {DB_SCHEMA}.cities      c  ON c.id  = o.city_id
LEFT JOIN {DB_SCHEMA}.regions     r  ON r.id  = c.region_id
LEFT JOIN {DB_SCHEMA}.countries   co ON co.id = r.country_id
LEFT JOIN {DB_SCHEMA}.websites    w  ON w.id  = o.website_id
LEFT JOIN {DB_SCHEMA}.organizations p ON p.id = o.parent_org_id
"""

VIEW_COUNT_BY_REGION_SQL = f"""
CREATE OR REPLACE VIEW {DB_SCHEMA}.v_count_by_region AS
SELECT
    r.name AS region,
    count(o.id) AS organizations,
    count(*) FILTER (WHERE o.is_branch) AS branches
FROM {DB_SCHEMA}.organizations o
JOIN {DB_SCHEMA}.cities  c ON c.id = o.city_id
JOIN {DB_SCHEMA}.regions r ON r.id = c.region_id
GROUP BY r.id, r.name
ORDER BY organizations DESC
"""


# --------------------------------------------------------------------------- API

def _get_json(url: str, data: bytes | None = None, retries: int = 4) -> dict:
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
        batch = _get_json(url, json.dumps(FILTERS, ensure_ascii=False).encode("utf-8")).get("content") or []
        if not batch:
            break
        for item in batch:
            by_id[item.get("organizationId")] = item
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
    cards: dict[int, dict] = {}
    missing = 0
    done = 0
    total = len(ids)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fetch_card, year, i): i for i in ids}
        for fut in as_completed(futures):
            org_id = futures[fut]
            try:
                card = fut.result()
            except Exception:  # noqa: BLE001
                card = None
            done += 1
            if card:
                cards[org_id] = card
            else:
                missing += 1
            if done % 200 == 0 or done == total:
                print(f"  карточки: {done}/{total} (получено {len(cards)}, без данных {missing})")
    return cards


# ------------------------------------------------------------------- normalize

def clean_text(value) -> str | None:
    if value is None:
        return None
    value = re.sub(r"\s+", " ", str(value)).strip()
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
    if value is None:
        return None
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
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
            "name": clean_text(item.get("humanReadableTitle")) or clean_text(item.get("shortTitle")),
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


def build_database(engine, items: list[dict], cards: dict[int, dict], meta: dict) -> dict:
    with engine.begin() as conn:
        conn.execute(select(func.pg_advisory_xact_lock(ADVISORY_LOCK_KEY)))
        conn.execute(CreateSchema(DB_SCHEMA, if_not_exists=True))
        Base.metadata.create_all(conn)
        conn.exec_driver_sql(VIEW_ORGANIZATIONS_SQL)
        conn.exec_driver_sql(VIEW_COUNT_BY_REGION_SQL)

    with Session(engine) as session, session.begin():
        loaded = load_dimensions(session, items, cards)
        upserted = upsert_organizations(session, loaded["org_rows"])
        org_ids = [row["id"] for row in loaded["org_rows"]]
        link_parents(session, loaded["pending_parents"], set(org_ids))
        links = sync_education_links(session, loaded["level_links"], org_ids)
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
        }
    stats["_upserted"] = upserted
    stats["_links"] = links
    return stats


def export_json(path: Path, items: list[dict], cards: dict[int, dict], meta: dict) -> None:
    records = []
    for item in items:
        card = cards.get(item["organizationId"]) or {}
        records.append({
            "id": item["organizationId"],
            "name": clean_text(item.get("humanReadableTitle")) or clean_text(item.get("shortTitle")),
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


def main() -> int:
    parser = argparse.ArgumentParser(description="Вузы Госуслуг -> PostgreSQL (схема vuznavigator).")
    parser.add_argument("--year", type=int, default=2026, help="год приёмной кампании (по умолчанию 2026)")
    parser.add_argument("--size", type=int, default=500, help="размер страницы списка")
    parser.add_argument("--workers", type=int, default=10, help="потоков для карточек")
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
    args = parser.parse_args()

    print(f"Запрашиваю список вузов за {args.year} год...")
    items = fetch_list(args.year, args.size)
    if not items:
        print("Список пуст.", file=sys.stderr)
        return 1
    print(f"Вузов в списке: {len(items)}")

    print(f"Запрашиваю карточки ({args.workers} потоков)...")
    cards = fetch_cards(args.year, [item["organizationId"] for item in items], args.workers)

    meta = {
        "source": "https://www.gosuslugi.ru/vuznavigator/universities",
        "api_list": API_HOST + LIST_PATH.format(year=args.year),
        "api_card": API_HOST + CARD_PATH.format(year=args.year, org_id="<id>"),
        "year": args.year,
        "parsed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "organizations": len(items),
        "with_card": len(cards),
    }

    engine = create_database_engine(args.database_url)
    try:
        stats = build_database(engine, items, cards, meta)
    finally:
        engine.dispose()

    if args.json:
        export_json(Path(args.json), items, cards, meta)

    print(f"\nГотово: {DB_SCHEMA} в PostgreSQL")
    print(f"  записано организаций за прогон: {stats.pop('_upserted')}")
    print(f"  связей вуз-уровень за прогон: {stats.pop('_links')}")
    for key, value in stats.items():
        print(f"  {key}: {value}")
    if args.json:
        print(f"  {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
