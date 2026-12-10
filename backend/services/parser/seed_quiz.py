#!/usr/bin/env python3
"""Load deterministic synthetic onboarding accounts and plans for database testing."""

from datetime import date

import psycopg

from .quiz_db import get_database_url, init_schema, save_plan

PREFIX = "synthetic-quiz:"
CITIES = ("Казань", "Томск", "Пермь", "Самара", "Уфа")
GOALS = ("college_or_university", "olympiad", "portfolio", "internship", "first_job")
STRATEGIES = {
    "self-study": {"title": "Самостоятельная подготовка", "synthetic": True},
    "course": {"title": "Курс с практикой", "synthetic": True},
    "project": {"title": "Учебный проект", "synthetic": True},
    "community": {"title": "Подготовка в сообществе", "synthetic": True},
}


def synthetic_answers(index: int) -> dict:
    school = index < 5
    explores = index % 2 == 0
    under_18 = index < 4 or 5 <= index <= 6
    answers = {
        "education_type": "school" if school else "vocational",
        "education_year": 7 + index if school else index - 4,
        "city": CITIES[index % len(CITIES)],
        "accepts_online": index % 3 != 0,
        "can_relocate": index % 2 == 1,
        "weekly_hours": ("1_2", "3_5", "6_plus")[index % 3],
        "monthly_budget_rub": 0 if index % 3 == 0 else 500 * (index + 1),
        "goals": [],
        "explore_interests": explores,
        "it_experience": ("beginner", "practiced", "experienced")[index % 3],
        "age_group": "under_18" if under_18 else "adult",
        "consent": True,
        "parent_consent": under_18,
    }
    if explores:
        pair = index // 2
        answers.update(
            creation_interest=("application", "interface")[pair % 2],
            task_interest=("data", "algorithm")[(pair // 2) % 2],
            work_interest=("team", "solo")[pair % 2],
        )
    else:
        goal_count = 1 + (index // 2) % 4
        answers["goals"] = [GOALS[(index + offset) % len(GOALS)] for offset in range(goal_count)]
        if index % 3 == 1:
            answers["target_date"] = date(2027, 6, 1)
    return answers


def seed(dsn: str | None = None) -> tuple[int, int]:
    target_dsn = dsn or get_database_url()
    init_schema(target_dsn)
    created_accounts = 0
    created_plans = 0
    strategy_ids = tuple(STRATEGIES)
    with psycopg.connect(target_dsn, connect_timeout=5) as conn:
        for index in range(12):
            account_id = f"{PREFIX}{index + 1:02d}"
            inserted = conn.execute(
                "INSERT INTO quiz.users (account_id) VALUES (%s) ON CONFLICT DO NOTHING RETURNING account_id",
                (account_id,),
            ).fetchone()
            if inserted is None:
                continue
            created_accounts += 1
            if index < 10:
                selected = [
                    strategy_ids[(index + offset) % len(strategy_ids)]
                    for offset in range(1 + index % len(strategy_ids))
                ]
                save_plan(conn, account_id, synthetic_answers(index), STRATEGIES, selected)
                created_plans += 1
    return created_accounts, created_plans


if __name__ == "__main__":
    accounts, plans = seed()
    print(f"Добавлено тестовых аккаунтов: {accounts}, планов: {plans}.")
