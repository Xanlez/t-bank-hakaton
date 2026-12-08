#!/usr/bin/env python3
"""MongoDB schema, indexes, and loader for MSU and SPbU admission & programs data."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.database import Database

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
MONGO_DB = os.getenv("MONGO_DB", "universities_db")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_db(uri: str = MONGO_URI, db_name: str = MONGO_DB) -> tuple[MongoClient, Database]:
    client = MongoClient(uri, serverSelectionTimeoutMS=5000)
    db = client[db_name]
    ensure_indexes(db)
    return client, db


def ensure_indexes(db: Database) -> None:
    db.universities.create_index([("slug", ASCENDING)], unique=True)
    db.programs.create_index([("university_slug", ASCENDING), ("level", ASCENDING)])
    db.programs.create_index([("code", ASCENDING)])
    db.passing_scores.create_index([("university_slug", ASCENDING), ("year", DESCENDING)])
    db.admission_sections.create_index([("university_slug", ASCENDING), ("section_key", ASCENDING)], unique=True)
    db.sync_runs.create_index([("started_at", DESCENDING)])


def to_int_or_none(val) -> int | None:
    if isinstance(val, int):
        return val
    if isinstance(val, str) and val.strip().isdigit():
        return int(val.strip())
    return None


def upsert_university(db: Database, uni: dict) -> None:
    doc = {**uni, "updated_at": now_iso()}
    db.universities.update_one({"slug": uni["slug"]}, {"$set": doc}, upsert=True)


def replace_programs(db: Database, university_slug: str, level: str, items: list[dict]) -> int:
    ts = now_iso()
    db.programs.delete_many({"university_slug": university_slug, "level": level})
    docs = []
    for item in items:
        prog_name = item.get("program_name") or item.get("description") or ""
        direction = item.get("direction") or item.get("description") or ""
        budget_raw = None if item.get("budget_seats") is None else str(item.get("budget_seats"))
        paid_raw = None if item.get("paid_seats") is None else str(item.get("paid_seats"))
        docs.append({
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
            "updated_at": ts,
        })
    if docs:
        db.programs.insert_many(docs)
    return len(docs)


def replace_sections(db: Database, university_slug: str, sections: list[dict]) -> None:
    ts = now_iso()
    db.admission_sections.delete_many({"university_slug": university_slug})
    if sections:
        docs = [{**sec, "university_slug": university_slug, "updated_at": ts} for sec in sections]
        db.admission_sections.insert_many(docs)


def replace_passing_scores(db: Database, university_slug: str, scores_dict: dict) -> None:
    db.passing_scores.delete_many({"university_slug": university_slug})
    docs = []
    for year_str, payload in scores_dict.items():
        if not year_str.isdigit() or not isinstance(payload, dict):
            continue
        year = int(year_str)
        for item in payload.get("items", []):
            docs.append({
                "university_slug": university_slug,
                "year": year,
                "faculty": item.get("faculty"),
                "program_name": item.get("program"),
                "passing_score": item.get("passing_score"),
            })
    if docs:
        db.passing_scores.insert_many(docs)


def load_msu(db: Database) -> int:
    msu_dir = DATA_DIR / "msu"
    adm = json.loads((msu_dir / "admission_info.json").read_text(encoding="utf-8"))
    bac = json.loads((msu_dir / "programs_bachelor.json").read_text(encoding="utf-8"))
    mag = json.loads((msu_dir / "programs_master.json").read_text(encoding="utf-8"))
    scores = json.loads((msu_dir / "passing_scores.json").read_text(encoding="utf-8"))

    upsert_university(
        db,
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

    replace_sections(db, "msu", sections)
    replace_passing_scores(db, "msu", scores)
    c1 = replace_programs(db, "msu", "bachelor_specialist", bac)
    c2 = replace_programs(db, "msu", "master", mag)
    return c1 + c2


def load_spbu(db: Database) -> int:
    spbu_dir = DATA_DIR / "spbu"
    adm = json.loads((spbu_dir / "admission_info.json").read_text(encoding="utf-8"))
    bac = json.loads((spbu_dir / "programs_bachelor.json").read_text(encoding="utf-8"))
    mag = json.loads((spbu_dir / "programs_master.json").read_text(encoding="utf-8"))

    upsert_university(
        db,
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

    replace_sections(db, "spbu", sections)
    c1 = replace_programs(db, "spbu", "bachelor_specialist", bac)
    c2 = replace_programs(db, "spbu", "master", mag)
    return c1 + c2


def load_all_to_db(uri: str = MONGO_URI, db_name: str = MONGO_DB) -> tuple[int, int]:
    client, db = get_db(uri, db_name)
    try:
        msu_count = load_msu(db)
        spbu_count = load_spbu(db)
        return msu_count, spbu_count
    finally:
        client.close()


if __name__ == "__main__":
    msu_n, spbu_n = load_all_to_db()
    print(f"Loaded into MongoDB ({MONGO_URI} / {MONGO_DB}): MSU={msu_n} programs, SPbU={spbu_n} programs")
