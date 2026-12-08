#!/usr/bin/env python3
"""Generate structured JSON and Markdown knowledge base files from MongoDB."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db as mongo_db

BASE_DIR = Path(__file__).resolve().parent.parent
KB_DIR = BASE_DIR / "data" / "knowledge_base"


def build_kb(kb_dir: Path = KB_DIR) -> None:
    kb_dir.mkdir(parents=True, exist_ok=True)
    client, db = mongo_db.get_db()
    kb_all = []

    try:
        for u in db.universities.find().sort("slug", 1):
            slug = u["slug"]

            stats = {}
            for lvl in ("bachelor_specialist", "master"):
                agg = list(
                    db.programs.aggregate([
                        {"$match": {"university_slug": slug, "level": lvl}},
                        {
                            "$group": {
                                "_id": None,
                                "cnt": {"$sum": 1},
                                "budget": {"$sum": {"$ifNull": ["$budget_seats", 0]}},
                                "paid": {"$sum": {"$ifNull": ["$paid_seats", 0]}},
                            }
                        },
                    ])
                )
                row = agg[0] if agg else {"cnt": 0, "budget": 0, "paid": 0}
                stats[lvl] = {
                    "programs_count": row["cnt"],
                    "budget_seats": row["budget"],
                    "paid_seats": row["paid"],
                }

            faculties = sorted(
                f for f in db.programs.distinct("faculty", {"university_slug": slug}) if f
            )

            sections = {}
            for s in db.admission_sections.find({"university_slug": slug}):
                sections[s["section_key"]] = {
                    "title": s.get("title"),
                    "source_url": s.get("source_url"),
                    "excerpt": (s.get("content") or "")[:2000],
                }

            uni_obj = {
                "slug": slug,
                "full_name": u["full_name"],
                "short_name": u["short_name"],
                "founded_year": u.get("founded_year"),
                "city": u.get("city"),
                "address": u.get("address"),
                "rector": u.get("rector"),
                "contacts": {
                    "phone": u.get("phone"),
                    "email": u.get("email"),
                    "admission_phone": u.get("admission_phone"),
                    "admission_email": u.get("admission_email"),
                    "admission_hours": u.get("admission_hours"),
                },
                "websites": {
                    "main": u.get("website"),
                    "admission": u.get("admission_website"),
                },
                "dormitories": (u.get("dormitories_info") or "")[:4000] if u.get("dormitories_info") else None,
                "admission_stats_2026": stats,
                "faculties_or_groups": faculties,
                "admission_sections": sections,
                "updated_at": u.get("updated_at"),
            }
            kb_all.append(uni_obj)

            bac_s = stats["bachelor_specialist"]
            mag_s = stats["master"]
            fac_lines = "\n".join(f"- {f}" for f in faculties)
            sec_lines = "\n".join(
                f"- **{v['title']}**: {v['source_url']}" for v in sections.values() if v.get("source_url")
            )

            md = f"""# {u['short_name']} — База знаний о вузе

## Общие сведения
- **Полное наименование:** {u['full_name']}
- **Сокращённое наименование:** {u['short_name']}
- **Год основания:** {u.get('founded_year') or '—'}
- **Город:** {u.get('city')}
- **Основной адрес:** {u.get('address')}
- **Ректор:** {u.get('rector') or 'см. официальный сайт'}
- **Официальный сайт:** {u.get('website')}
- **Сайт приёмной комиссии:** {u.get('admission_website')}

## Контакты и приёмная комиссия
- **Телефон вуза:** {u.get('phone')}
- **E-mail вуза:** {u.get('email')}
- **Телефон приёмной комиссии:** {u.get('admission_phone')}
- **E-mail приёмной комиссии:** {u.get('admission_email')}
- **График работы приёмной комиссии:** {u.get('admission_hours')}

## Приёмная кампания 2026 (сводка из БД)
- **Бакалавриат и специалитет:** {bac_s['programs_count']} позиций (бюджетных мест: {bac_s['budget_seats']}, платных мест: {bac_s['paid_seats']})
- **Магистратура:** {mag_s['programs_count']} позиций (бюджетных мест: {mag_s['budget_seats']}, платных мест: {mag_s['paid_seats']})

## Общежития
{uni_obj['dormitories'] or 'Информация об общежитиях размещена на официальном сайте приёмной комиссии.'}

## Факультеты / укрупнённые группы направлений
{fac_lines}

## Ключевые разделы и источники
{sec_lines}
"""
            (kb_dir / f"{slug}.md").write_text(md, encoding="utf-8")

        (kb_dir / "universities_kb.json").write_text(
            json.dumps(kb_all, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    finally:
        client.close()


if __name__ == "__main__":
    build_kb()
    print(f"Knowledge base generated in {KB_DIR}")
