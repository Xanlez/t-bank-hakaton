#!/usr/bin/env python3
"""Print all university knowledge base and admission data from PostgreSQL to console."""

import argparse
import signal
import sys
from pathlib import Path

signal.signal(signal.SIGPIPE, signal.SIG_DFL)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import db as pg_db


def print_header(title: str, char: str = "=") -> None:
    line = char * 80
    print(f"\n{line}\n{title}\n{line}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Вывод всех данных о вузах и поступлении из PostgreSQL в консоль.")
    parser.add_argument("--uni", choices=["msu", "spbu"], help="Фильтр по вузу (msu или spbu)")
    parser.add_argument("--level", choices=["bachelor_specialist", "master"], help="Фильтр по уровню")
    parser.add_argument("--full", action="store_true", help="Выводить полные тексты описаний и разделов")
    args = parser.parse_args()

    with pg_db.get_conn() as conn:
        with conn.cursor() as cur:
            print_header("ПОСЛЕДНИЕ СИНХРОНИЗАЦИИ POSTGRESQL")
            cur.execute("SELECT * FROM sync_runs ORDER BY id DESC LIMIT 5")
            for r in cur.fetchall():
                print(
                    f"  #{r['id']} | {r['status']} | start={r['started_at']} | "
                    f"MSU={r['msu_programs']} | SPbU={r['spbu_programs']} | has_changes={r['has_changes']}"
                )

            if args.uni:
                cur.execute("SELECT * FROM universities WHERE slug = %s ORDER BY slug", (args.uni,))
            else:
                cur.execute("SELECT * FROM universities ORDER BY slug")
            unis = cur.fetchall()

            for u in unis:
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

                print_header(f"РАЗДЕЛЫ О ПОСТУПЛЕНИИ — {u['short_name']}", "-")
                cur.execute("SELECT * FROM admission_sections WHERE university_slug = %s ORDER BY id", (slug,))
                for s in cur.fetchall():
                    print(f"\n* {s.get('title')} ({s.get('source_url')})")
                    content = s.get("content") or ""
                    if args.full:
                        print(content)
                    else:
                        print(content[:400].replace("\n", " ") + ("..." if len(content) > 400 else ""))

                if args.level:
                    cur.execute(
                        """
                        SELECT * FROM programs
                        WHERE university_slug = %s AND level = %s
                        ORDER BY level, faculty, code, program_name
                        """,
                        (slug, args.level),
                    )
                else:
                    cur.execute(
                        """
                        SELECT * FROM programs
                        WHERE university_slug = %s
                        ORDER BY level, faculty, code, program_name
                        """,
                        (slug,),
                    )
                programs = cur.fetchall()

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

                cur.execute(
                    """
                    SELECT * FROM passing_scores
                    WHERE university_slug = %s
                    ORDER BY year DESC, faculty, program_name
                    """,
                    (slug,),
                )
                scores = cur.fetchall()
                if scores:
                    print_header(f"ПРОХОДНЫЕ БАЛЛЫ — {u['short_name']} (всего: {len(scores)})", "-")
                    for sc in scores:
                        print(f"  [{sc['year']}] {sc.get('faculty') or '—'} | {sc.get('program_name')} -> {sc.get('passing_score')}")


if __name__ == "__main__":
    main()
