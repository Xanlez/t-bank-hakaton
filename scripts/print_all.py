#!/usr/bin/env python3
"""Print all university knowledge base and admission data from MongoDB to console."""

import argparse
import signal
import sys
from pathlib import Path

signal.signal(signal.SIGPIPE, signal.SIG_DFL)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db as mongo_db


def print_header(title: str, char: str = "=") -> None:
    line = char * 80
    print(f"\n{line}\n{title}\n{line}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Вывод всех данных о вузах и поступлении из MongoDB в консоль.")
    parser.add_argument("--uni", choices=["msu", "spbu"], help="Фильтр по вузу (msu или spbu)")
    parser.add_argument("--level", choices=["bachelor_specialist", "master"], help="Фильтр по уровню")
    parser.add_argument("--full", action="store_true", help="Выводить полные тексты описаний и разделов")
    args = parser.parse_args()

    client, db = mongo_db.get_db()
    try:
        # 1. История синхронизаций
        print_header("ПОСЛЕДНИЕ СИНХРОНИЗАЦИИ MONGODB")
        for r in db.sync_runs.find().sort("started_at", -1).limit(5):
            print(
                f"  {r['_id']} | {r.get('status')} | start={r.get('started_at')} | "
                f"MSU={r.get('msu_programs')} | SPbU={r.get('spbu_programs')}"
            )

        # 2. Вузы
        uni_filter = {"slug": args.uni} if args.uni else {}
        for u in db.universities.find(uni_filter).sort("slug", 1):
            slug = u["slug"]
            print_header(f"ВУЗ: {u['short_name']} ({slug.upper()})", "=")
            print(f"Полное название:    {u['full_name']}")
            print(f"Год основания:      {u.get('founded_year') or '—'}")
            print(f"Город:              {u.get('city')}")
            print(f"Адрес:              {u.get('address')}")
            print(f"Ректор:             {u.get('rector') or '—'}")
            print(f"Телефон:            {u.get('phone')}")
            print(f"E-mail:             {u.get('email')}")
            print(f"Приёмная комиссия:  {u.get('admission_phone')} | {u.get('admission_email')}")
            print(f"График работы ПК:   {u.get('admission_hours')}")
            print(f"Сайт:               {u.get('website')}")
            print(f"Сайт абитуриента:   {u.get('admission_website')}")
            print(f"Обновлено:          {u.get('updated_at')}")

            if u.get("dormitories_info"):
                dorm = u["dormitories_info"] if args.full else u["dormitories_info"][:500] + "..."
                print(f"\n[Общежития]\n{dorm}")

            # 3. Разделы о поступлении
            print_header(f"РАЗДЕЛЫ О ПОСТУПЛЕНИИ — {u['short_name']}", "-")
            for s in db.admission_sections.find({"university_slug": slug}):
                print(f"\n* {s.get('title')} ({s.get('source_url')})")
                content = s.get("content") or ""
                if args.full:
                    print(content)
                else:
                    print(content[:400].replace("\n", " ") + ("..." if len(content) > 400 else ""))

            # 4. Направления и программы
            prog_filter = {"university_slug": slug}
            if args.level:
                prog_filter["level"] = args.level

            programs = list(
                db.programs.find(prog_filter).sort([("level", 1), ("faculty", 1), ("code", 1), ("program_name", 1)])
            )
            print_header(f"ПРОГРАММЫ И НАПРАВЛЕНИЯ — {u['short_name']} (всего: {len(programs)})", "-")
            for idx, p in enumerate(programs, 1):
                exams = p.get("exams") or []
                exams_str = "; ".join(
                    f"{e.get('subject') or e.get('raw')}"
                    + (f" ({e['format']})" if e.get("format") else "")
                    + (f" [мин.бюджет: {e['min_score_budget']}]" if e.get("min_score_budget") else "")
                    for e in exams
                )
                tuition = f" | Стоимость РФ: {p['tuition_rf_rub']} руб." if p.get("tuition_rf_rub") else ""
                print(
                    f"[{idx}] ({p['level']}) {p.get('code') or '—'} | {p.get('program_name')}\n"
                    f"    Факультет/группа: {p.get('faculty') or '—'}\n"
                    f"    Форма: {p.get('study_form') or '—'} | Бюджет: {p.get('budget_seats_raw') or '—'} | "
                    f"Платно: {p.get('paid_seats_raw') or '—'}{tuition}"
                )
                if exams_str:
                    print(f"    ВИ/ЕГЭ: {exams_str}")
                if p.get("url"):
                    print(f"    URL: {p['url']}")
                if args.full and p.get("details_text"):
                    print(f"    Описание: {p['details_text'][:1000]}")

            # 5. Проходные баллы
            scores = list(
                db.passing_scores.find({"university_slug": slug}).sort([("year", -1), ("faculty", 1), ("program_name", 1)])
            )
            if scores:
                print_header(f"ПРОХОДНЫЕ БАЛЛЫ — {u['short_name']} (всего: {len(scores)})", "-")
                for sc in scores:
                    print(f"  [{sc['year']}] {sc.get('faculty') or '—'} | {sc.get('program_name')} -> {sc.get('passing_score')}")
    finally:
        client.close()


if __name__ == "__main__":
    main()
