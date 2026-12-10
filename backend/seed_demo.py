"""Populate demo databases with fictional records."""

import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from time import time
from uuid import UUID

from psycopg.types.json import Jsonb
from sqlalchemy.orm import Session

from .config import AUTH_WINDOW_SECONDS
from .db import models
from .db.session import create_database_engine, prepare_database
from .schemas.routes import Questionnaire, SavedPlan
from .services.auth import create_account
from .services.internships import db as internships
from .services.internships.facts import DIRECTIONS
from .services.parser.db import get_conn


def seed_users():
    engine = create_database_engine()
    prepare_database(engine)
    now = datetime.now(timezone.utc)
    titles = ("Выбрать программу", "Подготовиться к экзаменам", "Собрать портфолио", "Попробовать стажировку")
    plan = SavedPlan(
        routes=[
            dict(id=f"demo-{index}", title=title, summary="Синтетический маршрут для демонстрации.",
                 steps=[dict(title=title, description="Составить список задач на неделю.")])
            for index, title in enumerate(titles, 1)
        ],
        progress_by_route={"demo-1": [0]},
    ).model_dump(mode="json")
    with Session(engine) as db, db.begin():
        for index, score in enumerate((64, 81, 96), 1):
            account = create_account(db, f"demo-student-{index}@example.invalid", "DemoStudent!2026")
            if account is None:
                continue
            minor = index == 1
            answers = Questionnaire(
                education="school_11", city_code="77-moskva",
                format="any", relocation=False, paid_ok=False, weekly_time="3-5",
                goals=["admission_university"], deadline="school_year", directions=["data_analytics"],
                age_group="under_18" if minor else "adult",
                consent_processing=True, consent_parent=minor,
            ).model_dump(mode="json")
            user = dict(account_id=account.id)
            consent = dict(consent_version="demo-v1", consent_recorded_at=now)
            db.add_all([
                models.UserOnboarding(**user, answers=answers, route_plan=plan, **consent),
                models.Onboarding(
                    **user, education="school_11", city_code="77-moskva", city_name="Москва",
                    format="any", relocation=False, paid_ok=False, weekly_time="3-5",
                    goals=["admission_university"], deadline="school_year", directions=["data_analytics"],
                    skill_math=2, skill_algorithms=1, skill_programming=1, skill_english=1,
                    exams_passed=True, age_group="under_18" if minor else "adult",
                    consent_processing=True, consent_parent=minor, **consent,
                ),
                models.ProfileDetails(**user, display_name=f"Ученик Демо {index}", programming_languages=["python"]),
                models.Exam(**user, exam_type="ege", subject="informatics", score=score),
                models.Achievement(**user, type="course", title="Демо-курс анализа данных", year=2025,
                                   skills=["data_analysis"]),
                models.SkillNode(**user, skill="data_analysis", level=2, confidence="medium", sources=["test"]),
                models.SkillTestResult(**user, skill="data_analysis", level=2, score=score),
            ])
            token_hash = sha256(f"demo-{index}".encode()).digest()
            db.add(models.LoginSession(**user, token_hash=token_hash, expires_at=now + timedelta(days=1)))
            db.add(models.AuthAttempt(bucket=token_hash, window_start=int(time()) // AUTH_WINDOW_SECONDS, attempts=index))
            temporary_id = UUID(f"ea174030-a888-4e16-b9f4-{index:012d}")
            if db.get(models.TemporaryOnboarding, temporary_id) is None:
                db.add(models.TemporaryOnboarding(id=temporary_id, token_hash=token_hash, answers=answers,
                                                  route_plan=plan, expires_at=now + timedelta(days=1), **consent))


def seed_admissions():
    with get_conn() as db:
        db.exec_driver_sql("SELECT pg_advisory_xact_lock(84730220)")
        db.exec_driver_sql("""
            INSERT INTO universities (slug, full_name, short_name, city, website, content_hash, last_changed_at, updated_at)
            VALUES ('demo-university', 'Демонстрационный университет прикладных наук', 'ДУПН',
                    'Москва', 'https://university.example.invalid/', 'demo-v1', now(), now())
            ON CONFLICT (slug) DO NOTHING
        """)
        db.exec_driver_sql("""
            INSERT INTO programs (program_key, university_slug, level, code, program_name, study_form, budget_seats,
                                  paid_seats, content_hash, last_changed_at, updated_at)
            VALUES ('demo-analytics', 'demo-university', 'bachelor_specialist', '09.03.03', 'Аналитика данных', 'очная',
                    35, 20, 'demo-v1', now(), now()),
                   ('demo-software', 'demo-university', 'bachelor_specialist', '09.03.04', 'Инженерия ПО', 'очная',
                    20, 15, 'demo-v1', now(), now())
            ON CONFLICT (program_key) DO NOTHING
        """)
        db.exec_driver_sql("""
            INSERT INTO passing_scores (university_slug, year, program_name, passing_score, content_hash,
                                        last_changed_at, updated_at)
            SELECT 'demo-university', fixture.year, fixture.program, fixture.score, 'demo-v1', now(), now()
            FROM (VALUES (2024, 'Аналитика данных', '224'), (2025, 'Аналитика данных', '237'),
                         (2025, 'Инженерия ПО', '241')) AS fixture(year, program, score)
            WHERE NOT EXISTS (
                SELECT 1 FROM passing_scores WHERE university_slug = 'demo-university'
                AND year = fixture.year AND program_name = fixture.program
            )
        """)
        db.exec_driver_sql("""
            INSERT INTO admission_sections (university_slug, section_key, title, content,
                                            content_hash, last_changed_at, updated_at)
            VALUES ('demo-university', 'demo-rules', 'Правила приёма',
                    'Вымышленные условия: русский язык, профильная математика и информатика.',
                    'demo-v1', now(), now())
            ON CONFLICT (university_slug, section_key) DO NOTHING
        """)


def seed_internships():
    with internships.connect() as db:
        internships.prepare_database(db)
        db.execute("""
            INSERT INTO internship_sources (slug, name, url)
            VALUES ('demo-lab', 'Демо Лаб', 'https://internships.example.invalid/')
            ON CONFLICT (slug) DO NOTHING
        """)
        with db.cursor() as cursor:
            cursor.executemany("""
                INSERT INTO internship_pages (source_slug, url, title, excerpt, facts, is_snapshot)
                VALUES ('demo-lab', %s, %s, %s, %s, true)
                ON CONFLICT (source_slug, url) DO NOTHING
            """, [
                (f"https://internships.example.invalid/{slug}", title, excerpt, Jsonb({DIRECTIONS: [excerpt]}))
                for slug, title, excerpt in (
                    ("analytics", "Демо-стажировка по аналитике данных", "SQL и Python, гибридно, 20 часов в неделю."),
                    ("backend", "Демо-стажировка по бэкенду", "Python и PostgreSQL, удалённо, 30 часов в неделю."),
                )
            ])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", choices=("users", "admissions", "internships", "all"))
    args = parser.parse_args()
    for name, seed in (("users", seed_users), ("admissions", seed_admissions), ("internships", seed_internships)):
        if args.database in (name, "all"):
            seed()
            print(f"{name}: готово")


if __name__ == "__main__":
    main()
