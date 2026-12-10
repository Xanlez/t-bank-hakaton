#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Выгрузка вузов с Госуслуг (vuznavigator) в нормализованную SQLite.

Данные берутся из тех же открытых JSON-эндпоинтов, что и в браузере:
  список  POST /api/vuz-navigator/public/v1/<ГОД>/find-organizations?page=&size=
  карточка GET  /api/vuz-navigator/public/v1/<ГОД>/organization/<id>

Схема (3НФ, справочники + связь M:N для уровней образования):

  meta                        — параметры выгрузки (источник, дата, год)
  countries                   — страны
  regions                     — регионы (id = regionId Госуслуг), FK -> countries
  cities                      — города, UNIQUE(name, region_id), FK -> regions
  websites                    — сайты, UNIQUE(url), переиспользуются филиалами
  education_levels            — справочник уровней образования
  organizations               — вузы/филиалы, FK -> cities, websites, self (родительский вуз)
  organization_education_levels — M:N организация <-> уровень образования

  vuznavigator.sqlite   — база
  universities.json     — тот же набор данных плоско (для прежних скриптов)

Запуск:
    python build-vuznavigator-sqlite.py
    python build-vuznavigator-sqlite.py --db vuz-2026.sqlite --workers 12
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

API_HOST = "https://www.gosuslugi.ru"
LIST_PATH = "/api/vuz-navigator/public/v1/{year}/find-organizations"
CARD_PATH = "/api/vuz-navigator/public/v1/{year}/organization/{org_id}"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json",
    "Referer": "https://www.gosuslugi.ru/vuznavigator/universities",
    "Accept-Language": "ru",
}

FILTERS = {
    "educationLevels": [],
    "cityNames": [],
    "oksoCodes": [],
    "withoutAEE": False,
    "withoutPortfolio": False,
    "withoutMedicalExamination": False,
    "onlyForSpo": False,
    "onlyForVo": False,
    "forForeigners": False,
    "onlyCitizensRf": False,
    "withoutPreviewTours": False,
}

FLAGS = [
    "hostel",
    "militaryDepartment",
    "internship",
    "scientificLaboratory",
    "specialScholarships",
    "partnerProjects",
    "haveNecessaryEquipment",
    "havePracticEmpliyers",
    "haveAdditionalQualifications",
    "haveFinancialSocialSupport",
    "haveClubAssociation",
]

LEVEL_ORDER = [
    "Среднее профессиональное",
    "Базовое высшее образование",
    "Специализированное высшее образование",
    "Бакалавриат",
    "Специалитет",
    "Магистратура",
    "Аспирантура",
    "Ординатура",
    "Ассистентура-стажировка",
]

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE countries (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE regions (
    id         INTEGER PRIMARY KEY,             -- regionId Госуслуг
    name       TEXT NOT NULL UNIQUE,
    country_id INTEGER NOT NULL REFERENCES countries(id)
);

CREATE TABLE cities (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT NOT NULL,
    region_id INTEGER NOT NULL REFERENCES regions(id),
    UNIQUE (name, region_id)
);

CREATE TABLE websites (
    id  INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL UNIQUE
);

CREATE TABLE education_levels (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE,
    sort_order INTEGER NOT NULL
);

CREATE TABLE organizations (
    id                          INTEGER PRIMARY KEY,      -- organizationId Госуслуг
    name                        TEXT NOT NULL,
    short_title                 TEXT,
    full_title                  TEXT,
    city_id                     INTEGER REFERENCES cities(id),
    website_id                  INTEGER REFERENCES websites(id),
    email                       TEXT,
    phone                       TEXT,
    address                     TEXT,
    is_branch                   INTEGER NOT NULL DEFAULT 0 CHECK (is_branch IN (0, 1)),
    is_state                    INTEGER CHECK (is_state IN (0, 1)),
    parent_org_id               INTEGER REFERENCES organizations(id),
    hostel_capacity             INTEGER,
    hostel                      INTEGER NOT NULL DEFAULT 0 CHECK (hostel IN (0, 1)),
    military_department         INTEGER NOT NULL DEFAULT 0 CHECK (military_department IN (0, 1)),
    internship                  INTEGER NOT NULL DEFAULT 0 CHECK (internship IN (0, 1)),
    scientific_laboratory       INTEGER NOT NULL DEFAULT 0 CHECK (scientific_laboratory IN (0, 1)),
    special_scholarships        INTEGER NOT NULL DEFAULT 0 CHECK (special_scholarships IN (0, 1)),
    partner_projects            INTEGER NOT NULL DEFAULT 0 CHECK (partner_projects IN (0, 1)),
    necessary_equipment         INTEGER NOT NULL DEFAULT 0 CHECK (necessary_equipment IN (0, 1)),
    practice_employers          INTEGER NOT NULL DEFAULT 0 CHECK (practice_employers IN (0, 1)),
    additional_qualifications   INTEGER NOT NULL DEFAULT 0 CHECK (additional_qualifications IN (0, 1)),
    financial_social_support    INTEGER NOT NULL DEFAULT 0 CHECK (financial_social_support IN (0, 1)),
    club_association            INTEGER NOT NULL DEFAULT 0 CHECK (club_association IN (0, 1)),
    card_url                    TEXT
);

CREATE TABLE organization_education_levels (
    organization_id     INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    education_level_id  INTEGER NOT NULL REFERENCES education_levels(id),
    PRIMARY KEY (organization_id, education_level_id)
);

CREATE INDEX idx_regions_country      ON regions(country_id);
CREATE INDEX idx_cities_region        ON cities(region_id);
CREATE INDEX idx_org_city             ON organizations(city_id);
CREATE INDEX idx_org_website          ON organizations(website_id);
CREATE INDEX idx_org_parent           ON organizations(parent_org_id);
CREATE INDEX idx_org_branch           ON organizations(is_branch);
CREATE INDEX idx_org_name             ON organizations(name);
CREATE INDEX idx_oel_level            ON organization_education_levels(education_level_id);

CREATE VIEW v_organizations AS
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
    (SELECT group_concat(el.name, ', ')
       FROM organization_education_levels l
       JOIN education_levels el ON el.id = l.education_level_id
      WHERE l.organization_id = o.id) AS education_levels,
    o.parent_org_id,
    p.name AS parent_name,
    o.card_url
FROM organizations o
LEFT JOIN cities   c  ON c.id  = o.city_id
LEFT JOIN regions  r  ON r.id  = c.region_id
LEFT JOIN countries co ON co.id = r.country_id
LEFT JOIN websites w  ON w.id  = o.website_id
LEFT JOIN organizations p ON p.id = o.parent_org_id;

CREATE VIEW v_count_by_region AS
SELECT r.name AS region, count(o.id) AS organizations, sum(o.is_branch) AS branches
FROM organizations o
JOIN cities  c ON c.id = o.city_id
JOIN regions r ON r.id = c.region_id
GROUP BY r.id
ORDER BY organizations DESC;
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
            except Exception:
                card = None
            done += 1
            if card:
                cards[org_id] = card
            else:
                missing += 1
            if done % 200 == 0 or done == total:
                print(f"  карточки: {done}/{total} (получено {len(cards)}, без данных {missing})")
    return cards


# ---------------------------------------------------------------- нормализация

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


# ------------------------------------------------------------------- загрузка

def build_db(conn: sqlite3.Connection, items: list[dict], cards: dict[int, dict], meta: dict) -> None:
    conn.executescript(SCHEMA)
    cur = conn.cursor()

    cur.executemany("INSERT INTO meta(key, value) VALUES (?, ?)", [(k, str(v)) for k, v in meta.items()])

    countries: dict[str, int] = {}
    regions: dict[str, int] = {}
    cities: dict[tuple[str, int], int] = {}
    websites: dict[str, int] = {}
    levels: dict[str, int] = {}

    def level_sort(name: str) -> int:
        return LEVEL_ORDER.index(name) if name in LEVEL_ORDER else len(LEVEL_ORDER)

    org_rows = []
    level_links = []
    pending_parents: list[tuple[int, int]] = []

    for item in items:
        org_id = item["organizationId"]
        card = cards.get(org_id) or {}

        country_id = item.get("countryId") or card.get("countryId")
        country_name = clean_text(item.get("countryName") or card.get("countryName"))

        region_id = item.get("regionId")
        region_name = clean_text(item.get("regionName") or card.get("regionName"))

        city_name = clean_city(card.get("city") or item.get("city"))
        city_id = None

        if country_name:
            if country_name not in countries:
                row = cur.execute("SELECT id FROM countries WHERE name = ?", (country_name,)).fetchone()
                if row:
                    countries[country_name] = row[0]
                else:
                    cur.execute("INSERT INTO countries(id, name) VALUES (?, ?)", (country_id, country_name))
                    countries[country_name] = country_id
            country_id = countries[country_name]
        else:
            country_id = None

        if region_name and country_id:
            if region_name not in regions:
                row = cur.execute(
                    "SELECT id FROM regions WHERE name = ? OR id = ? LIMIT 1", (region_name, region_id)
                ).fetchone()
                if row:
                    regions[region_name] = row[0]
                else:
                    cur.execute(
                        "INSERT INTO regions(id, name, country_id) VALUES (?, ?, ?)",
                        (region_id, region_name, country_id),
                    )
                    regions[region_name] = region_id
            region_db_id = regions[region_name]
            if city_name:
                key = (city_name, region_db_id)
                if key not in cities:
                    cur.execute("INSERT INTO cities(name, region_id) VALUES (?, ?)", (city_name, region_db_id))
                    cities[key] = cur.lastrowid
                city_id = cities[key]

        site = clean_url(card.get("site"))
        website_id = None
        if site:
            if site not in websites:
                cur.execute("INSERT INTO websites(url) VALUES (?)", (site,))
                websites[site] = cur.lastrowid
            website_id = websites[site]

        for level_name in card.get("educationLevelsList") or []:
            level_name = clean_text(level_name)
            if not level_name:
                continue
            if level_name not in levels:
                cur.execute(
                    "INSERT INTO education_levels(name, sort_order) VALUES (?, ?)",
                    (level_name, level_sort(level_name)),
                )
                levels[level_name] = cur.lastrowid
            level_links.append((org_id, levels[level_name]))

        parent_id = card.get("parentOrgId") or 0
        flags = {f: int(bool(item.get(f))) for f in FLAGS}
        if parent_id and parent_id != org_id:
            pending_parents.append((org_id, parent_id))

        org_rows.append((
            org_id,
            clean_text(item.get("humanReadableTitle")) or clean_text(item.get("shortTitle")),
            clean_text(item.get("shortTitle")),
            clean_text(item.get("fullTitle")),
            city_id,
            website_id,
            clean_email(card.get("email")),
            clean_text(card.get("phone")),
            clean_text(card.get("address")),
            int(bool(item.get("filial"))),
            None if item.get("state") is None else int(bool(item.get("state"))),
            None,
            card.get("hostelCapacity"),
            flags["hostel"],
            flags["militaryDepartment"],
            flags["internship"],
            flags["scientificLaboratory"],
            flags["specialScholarships"],
            flags["partnerProjects"],
            flags["haveNecessaryEquipment"],
            flags["havePracticEmpliyers"],
            flags["haveAdditionalQualifications"],
            flags["haveFinancialSocialSupport"],
            flags["haveClubAssociation"],
            f"https://www.gosuslugi.ru/vuznavigator/universities/{org_id}",
        ))

    cur.executemany(
        """INSERT INTO organizations (
               id, name, short_title, full_title, city_id, website_id, email, phone, address,
               is_branch, is_state, parent_org_id, hostel_capacity,
               hostel, military_department, internship, scientific_laboratory, special_scholarships,
               partner_projects, necessary_equipment, practice_employers, additional_qualifications,
               financial_social_support, club_association, card_url)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        org_rows,
    )

    # ссылки на родительский вуз ставим после вставки всех записей, чтобы FK не падал
    cur.execute("SELECT id FROM organizations")
    existing = {r[0] for r in cur.fetchall()}
    linked = 0
    for org_id, parent_id in pending_parents:
        if parent_id in existing:
            cur.execute("UPDATE organizations SET parent_org_id = ? WHERE id = ?", (parent_id, org_id))
            linked += 1
    if linked != len(pending_parents):
        print(f"  родитель не найден для {len(pending_parents) - linked} организаций")

    cur.executemany(
        "INSERT OR IGNORE INTO organization_education_levels(organization_id, education_level_id) VALUES (?, ?)",
        level_links,
    )
    conn.commit()


def export_json(path: str, items: list[dict], cards: dict[int, dict], meta: dict) -> None:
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
            "region_id": item.get("regionId"),
            "country": clean_text(item.get("countryName")),
            "is_branch": item.get("filial"),
            "is_state": item.get("state"),
            "has_hostel": item.get("hostel"),
            "hostel_capacity": card.get("hostelCapacity"),
            "education_levels": card.get("educationLevelsList"),
            "card_url": f"https://www.gosuslugi.ru/vuznavigator/universities/{item['organizationId']}",
        })
    records.sort(key=lambda r: ((r["name"] or "").lower(), r["id"]))
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "universities": records}, f, ensure_ascii=False, indent=2)


def main() -> int:
    parser = argparse.ArgumentParser(description="Вузы Госуслуг -> нормализованная SQLite")
    parser.add_argument("--year", type=int, default=2026, help="год приёмной кампании (по умолчанию 2026)")
    parser.add_argument("--size", type=int, default=500, help="размер страницы списка")
    parser.add_argument("--workers", type=int, default=10, help="потоков для карточек")
    parser.add_argument("--db", default="vuznavigator.sqlite", help="файл базы")
    parser.add_argument("--json", default="universities.json", help="файл плоского JSON ('' — не писать)")
    args = parser.parse_args()

    print(f"Запрашиваю список вузов за {args.year} год...")
    items = fetch_list(args.year, args.size)
    if not items:
        print("Список пуст.", file=sys.stderr)
        return 1
    print(f"Вузов в списке: {len(items)}")

    print(f"Запрашиваю карточки ({args.workers} потоков)...")
    cards = fetch_cards(args.year, [i["organizationId"] for i in items], args.workers)

    meta = {
        "source": "https://www.gosuslugi.ru/vuznavigator/universities",
        "api_list": API_HOST + LIST_PATH.format(year=args.year),
        "api_card": API_HOST + CARD_PATH.format(year=args.year, org_id="<id>"),
        "year": args.year,
        "parsed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "organizations": len(items),
        "with_card": len(cards),
    }

    conn = sqlite3.connect(args.db)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        build_db(conn, items, cards, meta)
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        fk_errors = conn.execute("PRAGMA foreign_key_check").fetchall()
        stats = {
            "организаций": conn.execute("SELECT count(*) FROM organizations").fetchone()[0],
            "вузов": conn.execute("SELECT count(*) FROM organizations WHERE is_branch = 0").fetchone()[0],
            "филиалов": conn.execute("SELECT count(*) FROM organizations WHERE is_branch = 1").fetchone()[0],
            "регионов": conn.execute("SELECT count(*) FROM regions").fetchone()[0],
            "городов": conn.execute("SELECT count(*) FROM cities").fetchone()[0],
            "сайтов": conn.execute("SELECT count(*) FROM websites").fetchone()[0],
            "уровней образования": conn.execute("SELECT count(*) FROM education_levels").fetchone()[0],
            "связей вуз-уровень": conn.execute("SELECT count(*) FROM organization_education_levels").fetchone()[0],
        }
    finally:
        conn.close()

    if args.json:
        export_json(args.json, items, cards, meta)

    print("\nГотово:", args.db)
    for k, v in stats.items():
        print(f"  {k}: {v}")
    print(f"  integrity_check: {integrity}, нарушений FK: {len(fk_errors)}")
    if args.json:
        print(f"  {args.json}")
    return 0 if integrity == "ok" and not fk_errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
