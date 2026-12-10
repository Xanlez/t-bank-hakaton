#!/usr/bin/env python3
"""PostgreSQL schema, indexes, hash-based diffing, and loader for MSU and SPbU data."""

import hashlib
import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import cache
from pathlib import Path

from sqlalchemy import Connection

from ...db.session import create_database_engine
from .config import REQUIRED_FILES, stored_source_dir

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS universities (
    id SERIAL PRIMARY KEY,
    slug TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL,
    short_name TEXT NOT NULL,
    founded_year INTEGER,
    city TEXT,
    address TEXT,
    rector TEXT,
    phone TEXT,
    email TEXT,
    admission_phone TEXT,
    admission_email TEXT,
    admission_hours TEXT,
    website TEXT,
    admission_website TEXT,
    dormitories_info TEXT,
    content_hash TEXT NOT NULL,
    data_changed BOOLEAN NOT NULL DEFAULT TRUE,
    last_changed_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS programs (
    id SERIAL PRIMARY KEY,
    program_key TEXT UNIQUE NOT NULL,
    university_slug TEXT NOT NULL REFERENCES universities(slug) ON DELETE CASCADE,
    level TEXT NOT NULL,
    code TEXT,
    direction TEXT,
    program_name TEXT,
    faculty TEXT,
    study_form TEXT,
    duration TEXT,
    budget_seats INTEGER,
    paid_seats INTEGER,
    budget_seats_raw TEXT,
    paid_seats_raw TEXT,
    tuition_rf_rub TEXT,
    tuition_foreign_rub TEXT,
    url TEXT,
    details_text TEXT,
    exams JSONB NOT NULL DEFAULT '[]'::jsonb,
    content_hash TEXT NOT NULL,
    data_changed BOOLEAN NOT NULL DEFAULT TRUE,
    last_changed_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS passing_scores (
    id SERIAL PRIMARY KEY,
    university_slug TEXT NOT NULL REFERENCES universities(slug) ON DELETE CASCADE,
    year INTEGER NOT NULL,
    faculty TEXT,
    program_name TEXT,
    passing_score TEXT,
    content_hash TEXT NOT NULL,
    data_changed BOOLEAN NOT NULL DEFAULT TRUE,
    last_changed_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS admission_sections (
    id SERIAL PRIMARY KEY,
    university_slug TEXT NOT NULL REFERENCES universities(slug) ON DELETE CASCADE,
    section_key TEXT NOT NULL,
    title TEXT,
    content TEXT,
    source_url TEXT,
    content_hash TEXT NOT NULL,
    data_changed BOOLEAN NOT NULL DEFAULT TRUE,
    last_changed_at TIMESTAMPTZ NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL,
    UNIQUE (university_slug, section_key)
);

CREATE TABLE IF NOT EXISTS sync_runs (
    id SERIAL PRIMARY KEY,
    started_at TIMESTAMPTZ NOT NULL,
    finished_at TIMESTAMPTZ,
    status TEXT NOT NULL,
    msu_programs INTEGER DEFAULT 0,
    spbu_programs INTEGER DEFAULT 0,
    has_changes BOOLEAN DEFAULT FALSE,
    diff_stats JSONB,
    error_message TEXT
);

CREATE TABLE IF NOT EXISTS crawl_sources (
    id SERIAL PRIMARY KEY,
    slug TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    city TEXT,
    start_url TEXT NOT NULL,
    allowed_domains JSONB NOT NULL DEFAULT '[]'::jsonb,
    max_depth INTEGER NOT NULL DEFAULT 3,
    max_pages INTEGER NOT NULL DEFAULT 30,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    last_crawled_at TIMESTAMPTZ,
    last_run_hash TEXT,
    last_pages_count INTEGER DEFAULT 0,
    last_status TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_programs_uni_level ON programs(university_slug, level);
CREATE INDEX IF NOT EXISTS idx_programs_code ON programs(code);
CREATE INDEX IF NOT EXISTS idx_programs_changed ON programs(data_changed);
CREATE INDEX IF NOT EXISTS idx_passing_uni_year ON passing_scores(university_slug, year DESC);
CREATE INDEX IF NOT EXISTS idx_sections_uni_key ON admission_sections(university_slug, section_key);
CREATE INDEX IF NOT EXISTS idx_sync_runs_started ON sync_runs(started_at DESC);
CREATE INDEX IF NOT EXISTS idx_crawl_sources_enabled ON crawl_sources(enabled, slug);
"""

DEFAULT_CRAWL_SOURCES = (
    ("msu", "МГУ имени М.В. Ломоносова", "Москва", "https://cpk.msu.ru/"),
    ("spbu", "СПбГУ", "Санкт-Петербург", "https://abiturient.spbu.ru/"),
)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def compute_hash(payload: dict) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@cache
def get_engine():
    engine = create_database_engine(os.getenv("PARSER_DATABASE_URL") or None)
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql("SELECT pg_advisory_xact_lock(84730220)")
            conn.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS admissions")
            conn.exec_driver_sql("SET LOCAL search_path TO admissions, pg_catalog")
            conn.exec_driver_sql(SCHEMA_SQL)
            for slug, name, city, url in DEFAULT_CRAWL_SOURCES:
                conn.exec_driver_sql(
                    """
                    INSERT INTO crawl_sources (slug, name, city, start_url)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (slug) DO NOTHING
                    """,
                    (slug, name, city, url),
                )
    except Exception:
        engine.dispose()
        raise
    return engine


@cache
def get_read_engine():
    return create_database_engine(os.getenv("PARSER_DATABASE_URL") or None)


@contextmanager
def get_read_conn():
    with get_read_engine().begin() as conn:
        conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        conn.exec_driver_sql("SET LOCAL search_path TO admissions, pg_catalog")
        yield conn


@contextmanager
def get_conn():
    with get_engine().begin() as conn:
        conn.exec_driver_sql("SET LOCAL search_path TO admissions, pg_catalog")
        yield conn


def list_crawl_sources(conn: Connection, enabled_only: bool = False) -> list[dict]:
    sql = "SELECT * FROM crawl_sources"
    if enabled_only:
        sql += " WHERE enabled = TRUE"
    sql += " ORDER BY id"
    return [dict(r) for r in conn.exec_driver_sql(sql).mappings().all()]


def upsert_crawl_source(
    conn: Connection,
    slug: str,
    name: str,
    start_url: str,
    city: str | None = None,
    allowed_domains: list[str] | None = None,
    max_depth: int = 3,
    max_pages: int = 30,
    enabled: bool = True,
) -> dict:
    ts = now_iso()
    domains_json = json.dumps(allowed_domains or [], ensure_ascii=False)
    row = conn.exec_driver_sql(
        """
        INSERT INTO crawl_sources (
            slug, name, city, start_url, allowed_domains,
            max_depth, max_pages, enabled, created_at, updated_at
        ) VALUES (%s, %s, %s, %s, CAST(%s AS jsonb), %s, %s, %s, %s, %s)
        ON CONFLICT (slug) DO UPDATE SET
            name = EXCLUDED.name,
            city = EXCLUDED.city,
            start_url = EXCLUDED.start_url,
            allowed_domains = EXCLUDED.allowed_domains,
            max_depth = EXCLUDED.max_depth,
            max_pages = EXCLUDED.max_pages,
            enabled = EXCLUDED.enabled,
            updated_at = EXCLUDED.updated_at
        RETURNING *
        """,
        (slug, name, city, start_url, domains_json, max_depth, max_pages, enabled, ts, ts),
    ).mappings().first()
    return dict(row)


def set_crawl_source_enabled(conn: Connection, slug: str, enabled: bool) -> bool:
    res = conn.exec_driver_sql(
        "UPDATE crawl_sources SET enabled = %s, updated_at = %s WHERE slug = %s",
        (enabled, now_iso(), slug),
    )
    return res.rowcount > 0


def delete_crawl_source(conn: Connection, slug: str) -> bool:
    res = conn.exec_driver_sql("DELETE FROM crawl_sources WHERE slug = %s", (slug,))
    return res.rowcount > 0


def update_crawl_source_status(
    conn: Connection,
    slug: str,
    run_hash: str | None,
    pages_count: int,
    status: str,
) -> None:
    ts = now_iso()
    conn.exec_driver_sql(
        """
        UPDATE crawl_sources
        SET last_crawled_at = %s,
            last_run_hash = %s,
            last_pages_count = %s,
            last_status = %s,
            updated_at = %s
        WHERE slug = %s
        """,
        (ts, run_hash, pages_count, status, ts, slug),
    )


def ensure_university_stub(
    conn: Connection,
    slug: str,
    name: str,
    start_url: str,
    city: str | None = None,
) -> None:
    ts = now_iso()
    h = compute_hash({"slug": slug, "name": name, "start_url": start_url, "city": city})
    conn.exec_driver_sql(
        """
        INSERT INTO universities (
            slug, full_name, short_name, city, admission_website,
            content_hash, data_changed, last_changed_at, updated_at
        ) VALUES (%s, %s, %s, %s, %s, %s, TRUE, %s, %s)
        ON CONFLICT (slug) DO NOTHING
        """,
        (slug, name, name, city, start_url, h, ts, ts),
    )


@contextmanager
def sync_lock():
    with get_engine().connect() as conn:
        if not conn.exec_driver_sql("SELECT pg_try_advisory_lock(84730221)").scalar_one():
            raise RuntimeError("Уже выполняется импорт данных о поступлении.")
        conn.commit()
        try:
            yield
        finally:
            conn.exec_driver_sql("SELECT pg_advisory_unlock(84730221)")


def to_int_or_none(val) -> int | None:
    if isinstance(val, int):
        return val
    if isinstance(val, str) and val.strip().isdigit():
        return int(val.strip())
    return None


def upsert_university(conn: Connection, uni: dict) -> dict:
    ts = now_iso()
    h = compute_hash(uni)
    result = conn.exec_driver_sql(
        "SELECT content_hash, last_changed_at FROM universities WHERE slug = %s",
        (uni["slug"],),
    )
    existing = result.mappings().first()
    changed = (existing is None) or (existing["content_hash"] != h)
    last_changed = ts if changed else existing["last_changed_at"]

    conn.exec_driver_sql(
        """
        INSERT INTO universities (
            slug, full_name, short_name, founded_year, city, address, rector,
            phone, email, admission_phone, admission_email, admission_hours,
            website, admission_website, dormitories_info,
            content_hash, data_changed, last_changed_at, updated_at
        ) VALUES (
            %(slug)s, %(full_name)s, %(short_name)s, %(founded_year)s, %(city)s, %(address)s, %(rector)s,
            %(phone)s, %(email)s, %(admission_phone)s, %(admission_email)s, %(admission_hours)s,
            %(website)s, %(admission_website)s, %(dormitories_info)s,
            %(content_hash)s, %(data_changed)s, %(last_changed_at)s, %(updated_at)s
        )
        ON CONFLICT (slug) DO UPDATE SET
            full_name = EXCLUDED.full_name,
            short_name = EXCLUDED.short_name,
            founded_year = EXCLUDED.founded_year,
            city = EXCLUDED.city,
            address = EXCLUDED.address,
            rector = EXCLUDED.rector,
            phone = EXCLUDED.phone,
            email = EXCLUDED.email,
            admission_phone = EXCLUDED.admission_phone,
            admission_email = EXCLUDED.admission_email,
            admission_hours = EXCLUDED.admission_hours,
            website = EXCLUDED.website,
            admission_website = EXCLUDED.admission_website,
            dormitories_info = EXCLUDED.dormitories_info,
            content_hash = EXCLUDED.content_hash,
            data_changed = EXCLUDED.data_changed,
            last_changed_at = EXCLUDED.last_changed_at,
            updated_at = EXCLUDED.updated_at
        """,
        {
            **uni,
            "founded_year": uni.get("founded_year"),
            "rector": uni.get("rector"),
            "dormitories_info": uni.get("dormitories_info"),
            "content_hash": h,
            "data_changed": changed,
            "last_changed_at": last_changed,
            "updated_at": ts,
        },
    )
    return {"added": int(existing is None), "updated": int(existing is not None and changed), "unchanged": int(not changed)}


def _program_key(doc: dict) -> str:
    return "|".join([
        doc.get("university_slug") or "",
        doc.get("level") or "",
        doc.get("code") or "",
        doc.get("faculty") or "",
        doc.get("program_name") or "",
        doc.get("study_form") or "",
    ])


def sync_programs(conn: Connection, university_slug: str, level: str, items: list[dict]) -> dict:
    ts = now_iso()
    result = conn.exec_driver_sql(
        "SELECT id, program_key, content_hash, last_changed_at FROM programs WHERE university_slug = %s AND level = %s",
        (university_slug, level),
    )
    existing_by_key = {r["program_key"]: r for r in result.mappings().all()}

    stats = {"total": 0, "added": 0, "updated": 0, "unchanged": 0, "deleted": 0}
    key_counts: dict[str, int] = {}
    seen_keys = set()

    for item in items:
        prog_name = item.get("program_name") or item.get("description") or ""
        direction = item.get("direction") or item.get("description") or ""
        budget_raw = None if item.get("budget_seats") is None else str(item.get("budget_seats"))
        paid_raw = None if item.get("paid_seats") is None else str(item.get("paid_seats"))

        core = {
            "university_slug": university_slug,
            "level": level,
            "code": item.get("code"),
            "direction": direction,
            "program_name": prog_name,
            "faculty": item.get("faculty") or item.get("group"),
            "study_form": item.get("study_form"),
            "duration": item.get("duration"),
            "budget_seats": to_int_or_none(item.get("budget_seats")),
            "paid_seats": to_int_or_none(item.get("paid_seats")),
            "budget_seats_raw": budget_raw,
            "paid_seats_raw": paid_raw,
            "tuition_rf_rub": item.get("tuition_rf_rub"),
            "tuition_foreign_rub": item.get("tuition_foreign_rub"),
            "url": item.get("url"),
            "details_text": item.get("details_text"),
            "exams": item.get("exams") or [],
        }
        base_k = _program_key(core)
        occ = key_counts.get(base_k, 0)
        key_counts[base_k] = occ + 1
        prog_key = f"{base_k}#{occ}"
        seen_keys.add(prog_key)
        h = compute_hash(core)

        prev = existing_by_key.get(prog_key)
        stats["total"] += 1

        if prev is None:
            stats["added"] += 1
            conn.exec_driver_sql(
                """
                INSERT INTO programs (
                    program_key, university_slug, level, code, direction, program_name,
                    faculty, study_form, duration, budget_seats, paid_seats,
                    budget_seats_raw, paid_seats_raw, tuition_rf_rub, tuition_foreign_rub,
                    url, details_text, exams, content_hash, data_changed, last_changed_at, updated_at
                ) VALUES (
                    %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s, CAST(%s AS jsonb), %s, TRUE, %s, %s
                )
                """,
                (
                    prog_key, university_slug, level, core["code"], core["direction"], core["program_name"],
                    core["faculty"], core["study_form"], core["duration"], core["budget_seats"], core["paid_seats"],
                    core["budget_seats_raw"], core["paid_seats_raw"], core["tuition_rf_rub"], core["tuition_foreign_rub"],
                    core["url"], core["details_text"], json.dumps(core["exams"], ensure_ascii=False), h, ts, ts,
                ),
            )
        elif prev["content_hash"] != h:
            stats["updated"] += 1
            conn.exec_driver_sql(
                """
                UPDATE programs SET
                    code=%s, direction=%s, program_name=%s, faculty=%s, study_form=%s, duration=%s,
                    budget_seats=%s, paid_seats=%s, budget_seats_raw=%s, paid_seats_raw=%s,
                    tuition_rf_rub=%s, tuition_foreign_rub=%s, url=%s, details_text=%s, exams=CAST(%s AS jsonb),
                    content_hash=%s, data_changed=TRUE, last_changed_at=%s, updated_at=%s
                WHERE id=%s
                """,
                (
                    core["code"], core["direction"], core["program_name"], core["faculty"], core["study_form"], core["duration"],
                    core["budget_seats"], core["paid_seats"], core["budget_seats_raw"], core["paid_seats_raw"],
                    core["tuition_rf_rub"], core["tuition_foreign_rub"], core["url"], core["details_text"], json.dumps(core["exams"], ensure_ascii=False),
                    h, ts, ts, prev["id"],
                ),
            )
        else:
            stats["unchanged"] += 1
            conn.exec_driver_sql(
                "UPDATE programs SET data_changed=FALSE, updated_at=%s WHERE id=%s",
                (ts, prev["id"]),
            )

    stale_ids = [r["id"] for k, r in existing_by_key.items() if k not in seen_keys]
    if stale_ids:
        result = conn.exec_driver_sql("DELETE FROM programs WHERE id = ANY(%s)", (stale_ids,))
        stats["deleted"] = result.rowcount

    return stats


def sync_sections(conn: Connection, university_slug: str, sections: list[dict]) -> dict:
    ts = now_iso()
    result = conn.exec_driver_sql(
        "SELECT section_key, content_hash, last_changed_at FROM admission_sections WHERE university_slug = %s",
        (university_slug,),
    )
    existing = {r["section_key"]: r for r in result.mappings().all()}

    stats = {"added": 0, "updated": 0, "unchanged": 0, "deleted": 0}
    seen_keys = set()

    for sec in sections:
        key = sec["section_key"]
        seen_keys.add(key)
        core = {
            "university_slug": university_slug,
            "section_key": key,
            "title": sec.get("title"),
            "content": sec.get("content"),
            "source_url": sec.get("source_url"),
        }
        h = compute_hash(core)
        prev = existing.get(key)
        changed = (prev is None) or (prev["content_hash"] != h)

        if prev is None:
            stats["added"] += 1
        elif changed:
            stats["updated"] += 1
        else:
            stats["unchanged"] += 1

        last_changed = ts if changed else prev["last_changed_at"]
        conn.exec_driver_sql(
            """
            INSERT INTO admission_sections (
                university_slug, section_key, title, content, source_url,
                content_hash, data_changed, last_changed_at, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (university_slug, section_key) DO UPDATE SET
                title = EXCLUDED.title,
                content = EXCLUDED.content,
                source_url = EXCLUDED.source_url,
                content_hash = EXCLUDED.content_hash,
                data_changed = EXCLUDED.data_changed,
                last_changed_at = EXCLUDED.last_changed_at,
                updated_at = EXCLUDED.updated_at
            """,
            (university_slug, key, core["title"], core["content"], core["source_url"], h, changed, last_changed, ts),
        )

    stale = [k for k in existing if k not in seen_keys]
    if stale:
        conn.exec_driver_sql(
            "DELETE FROM admission_sections WHERE university_slug = %s AND section_key = ANY(%s)",
            (university_slug, stale),
        )
        stats["deleted"] = result.rowcount
    return stats


def sync_passing_scores(conn: Connection, university_slug: str, scores_dict: dict) -> dict:
    ts = now_iso()
    new_docs = []
    for year_str, payload in scores_dict.items():
        if not year_str.isdigit() or not isinstance(payload, dict):
            continue
        year = int(year_str)
        for item in payload.get("items", []):
            core = {
                "university_slug": university_slug,
                "year": year,
                "faculty": item.get("faculty"),
                "program_name": item.get("program"),
                "passing_score": item.get("passing_score"),
            }
            new_docs.append((core, compute_hash(core)))

    result = conn.exec_driver_sql("SELECT content_hash FROM passing_scores WHERE university_slug = %s", (university_slug,))
    existing_hashes = {r["content_hash"] for r in result.mappings().all()}
    new_hashes = {h for _, h in new_docs}

    if existing_hashes and existing_hashes == new_hashes:
        conn.exec_driver_sql(
            "UPDATE passing_scores SET data_changed = FALSE, updated_at = %s WHERE university_slug = %s",
            (ts, university_slug),
        )
        return {"added": 0, "unchanged": len(new_docs), "deleted": 0}

    conn.exec_driver_sql("DELETE FROM passing_scores WHERE university_slug = %s", (university_slug,))
    for core, h in new_docs:
        changed = h not in existing_hashes
        conn.exec_driver_sql(
            """
            INSERT INTO passing_scores (
                university_slug, year, faculty, program_name, passing_score,
                content_hash, data_changed, last_changed_at, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                university_slug, core["year"], core["faculty"], core["program_name"],
                core["passing_score"], h, changed, ts, ts,
            ),
        )

    added = len(new_hashes - existing_hashes)
    deleted = len(existing_hashes - new_hashes)
    return {"added": added, "unchanged": len(new_docs) - added, "deleted": deleted}


def load_msu(conn: Connection, msu_dir: Path) -> dict:
    adm = json.loads((msu_dir / "admission_info.json").read_text(encoding="utf-8"))
    bac = json.loads((msu_dir / "programs_bachelor.json").read_text(encoding="utf-8"))
    mag = json.loads((msu_dir / "programs_master.json").read_text(encoding="utf-8"))
    scores = json.loads((msu_dir / "passing_scores.json").read_text(encoding="utf-8"))

    uni_stats = upsert_university(
        conn,
        {
            "slug": "msu",
            "full_name": "Федеральное государственное бюджетное образовательное учреждение высшего образования «Московский государственный университет имени М.В. Ломоносова»",
            "short_name": "МГУ имени М.В. Ломоносова",
            "founded_year": 1755,
            "city": "Москва",
            "address": "119991, Российская Федерация, Москва, Ленинские горы, д. 1",
            "rector": "Садовничий Виктор Антонович",
            "phone": "+7 (495) 939-10-00",
            "email": "info@org.msu.ru",
            "admission_phone": "8 800 444 51 15 (горячая линия), +7 (495) 939-10-00",
            "admission_email": "info@org.msu.ru",
            "admission_hours": "См. график работы приёмных комиссий (cpk.msu.ru/files/2026/schedule.pdf)",
            "website": "https://www.msu.ru/",
            "admission_website": "https://cpk.msu.ru/",
            "dormitories_info": (adm.get("dormitories") or {}).get("text"),
        },
    )

    sections = []
    for key, title, url in [
        ("main_text", "Главная информация ЦПК МГУ", "https://cpk.msu.ru/"),
        ("faq_text", "Часто задаваемые вопросы (FAQ 2026)", "https://cpk.msu.ru/2026/faq"),
        ("minimum_scores_text", "Минимальные баллы 2026", "https://cpk.msu.ru/files/2026/minimum.pdf"),
        ("schedule_text", "График работы приёмных комиссий 2026", "https://cpk.msu.ru/files/2026/schedule.pdf"),
        ("bachelor_exam_schedule_text", "Расписание ВИ бакалавриата/специалитета 2026", "https://cpk.msu.ru/files/2026/bak_exams.pdf"),
        ("master_exam_schedule_text", "Расписание ВИ магистратуры 2026", "https://cpk.msu.ru/files/2026/mag_exams.pdf"),
    ]:
        if adm.get(key):
            sections.append({"section_key": key, "title": title, "content": adm[key], "source_url": url})

    if isinstance(adm.get("olympiads"), dict) and adm["olympiads"].get("text"):
        sections.append({
            "section_key": "olympiads",
            "title": "Олимпиады школьников и особые права",
            "content": adm["olympiads"]["text"],
            "source_url": adm["olympiads"].get("url"),
        })

    sec_stats = sync_sections(conn, "msu", sections)
    score_stats = sync_passing_scores(conn, "msu", scores)
    bac_stats = sync_programs(conn, "msu", "bachelor_specialist", bac)
    mag_stats = sync_programs(conn, "msu", "master", mag)
    return {
        "university": uni_stats,
        "sections": sec_stats,
        "passing_scores": score_stats,
        "bachelor_specialist": bac_stats,
        "master": mag_stats,
        "total_programs": bac_stats["total"] + mag_stats["total"],
    }


def load_spbu(conn: Connection, spbu_dir: Path) -> dict:
    adm = json.loads((spbu_dir / "admission_info.json").read_text(encoding="utf-8"))
    bac = json.loads((spbu_dir / "programs_bachelor.json").read_text(encoding="utf-8"))
    mag = json.loads((spbu_dir / "programs_master.json").read_text(encoding="utf-8"))

    uni_stats = upsert_university(
        conn,
        {
            "slug": "spbu",
            "full_name": "Федеральное государственное бюджетное образовательное учреждение высшего образования «Санкт-Петербургский государственный университет»",
            "short_name": "СПбГУ",
            "founded_year": 1724,
            "city": "Санкт-Петербург",
            "address": "Россия, 199034, Санкт-Петербург, Университетская наб., д. 7–9",
            "rector": None,
            "phone": "+7 (812) 325-87-36 (факс)",
            "email": "spbu@spbu.ru",
            "admission_phone": "+7 (812) 994-64-43 (Информационный центр), +7 (812) 363-66-33 (иностранные граждане)",
            "admission_email": "abiturient@spbu.ru (РФ), admission@spbu.ru (иностранные граждане)",
            "admission_hours": "Пн–пт 10:00–18:00 (консультирование по телефону и e-mail)",
            "website": "https://spbu.ru/",
            "admission_website": "https://abiturient.spbu.ru/",
            "dormitories_info": None,
        },
    )

    sections = []
    for key, title in [
        ("bachelor_page", "Поступление в бакалавриат и специалитет"),
        ("master_page", "Поступление в магистратуру"),
        ("calendar_bachelor", "Календарь приёма (бакалавриат и специалитет)"),
        ("calendar_master", "Календарь приёма (магистратура)"),
        ("general_info", "Общая информация и нормативные документы"),
        ("contacts", "Контакты приёмной комиссии"),
        ("olympiads", "Олимпиады и конкурсы"),
        ("targeted_education", "Целевое обучение"),
        ("foreign_applicants", "Приём иностранных граждан"),
    ]:
        block = adm.get(key)
        if isinstance(block, dict) and block.get("text"):
            sections.append({
                "section_key": key,
                "title": title,
                "content": block["text"],
                "source_url": block.get("url"),
            })

    sec_stats = sync_sections(conn, "spbu", sections)
    bac_stats = sync_programs(conn, "spbu", "bachelor_specialist", bac)
    mag_stats = sync_programs(conn, "spbu", "master", mag)
    return {
        "university": uni_stats,
        "sections": sec_stats,
        "bachelor_specialist": bac_stats,
        "master": mag_stats,
        "total_programs": bac_stats["total"] + mag_stats["total"],
    }


def _has_changes(stats: dict) -> bool:
    for v in stats.values():
        if isinstance(v, dict):
            if v.get("added", 0) or v.get("updated", 0) or v.get("deleted", 0):
                return True
    return False


def load_all_to_db(source_dirs: dict[str, Path] | None = None) -> dict:
    if source_dirs is None:
        source_dirs = {slug: stored_source_dir(slug) for slug in REQUIRED_FILES}
    loaders = {"msu": load_msu, "spbu": load_spbu}
    with get_conn() as conn:
        stats = {slug: loaders[slug](conn, path) for slug, path in source_dirs.items()}
    return {
        "msu_programs": stats.get("msu", {}).get("total_programs", 0),
        "spbu_programs": stats.get("spbu", {}).get("total_programs", 0),
        "has_changes": any(_has_changes(value) for value in stats.values()),
        **stats,
    }


if __name__ == "__main__":
    with sync_lock():
        summary = load_all_to_db()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
