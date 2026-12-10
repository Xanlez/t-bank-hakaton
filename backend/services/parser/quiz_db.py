"""Store authenticated accounts' onboarding plans in the project's PostgreSQL database."""

import os
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from . import config as _parser_config  # noqa: F401  (loads .env)


def get_database_url() -> str:
    return (
        os.getenv("PARSER_DATABASE_URL")
        or os.getenv("DATABASE_URL")
        or "postgresql://postgres@127.0.0.1:5432/universities_db"
    )

SCHEMA_PATH = Path(__file__).with_name("quiz_schema.sql")

ANSWER_FIELDS = (
    "education_type", "education_year", "city", "accepts_online", "can_relocate",
    "weekly_hours", "monthly_budget_rub", "goals", "explore_interests", "it_experience",
    "target_date", "creation_interest", "task_interest", "work_interest", "age_group",
    "consent", "parent_consent",
)
OPTIONAL_ANSWERS = {
    "target_date": None,
    "creation_interest": None,
    "task_interest": None,
    "work_interest": None,
    "parent_consent": False,
}
PLAN_FIELDS = ANSWER_FIELDS + ("routes", "selected_strategy_ids")


def init_schema(dsn: str | None = None) -> None:
    with psycopg.connect(dsn or get_database_url(), connect_timeout=5) as conn:
        conn.execute(SCHEMA_PATH.read_text(encoding="utf-8"))


def save_plan(conn, account_id: str, answers: dict, routes: dict, selected_strategy_ids: list[str]) -> None:
    """Replace the saved plan for an account ID supplied by the authentication layer."""
    values = {**OPTIONAL_ANSWERS, **answers}
    values["city"] = values["city"].strip()
    values["goals"] = list(dict.fromkeys(values["goals"]))
    values["routes"] = Jsonb(routes)
    values["selected_strategy_ids"] = list(dict.fromkeys(selected_strategy_ids))
    params = {name: values[name] for name in PLAN_FIELDS}
    params["account_id"] = account_id

    # SQL identifiers come from the fixed field list above.
    fields = ", ".join(PLAN_FIELDS)
    placeholders = ", ".join(f"%({name})s" for name in PLAN_FIELDS)
    updates = ", ".join(f"{name} = EXCLUDED.{name}" for name in PLAN_FIELDS)
    with conn.transaction():
        conn.execute(
            "INSERT INTO quiz.users (account_id) VALUES (%s) ON CONFLICT DO NOTHING",
            (account_id,),
        )
        conn.execute(
            f"""
            INSERT INTO quiz.plans (account_id, {fields})
            VALUES (%(account_id)s, {placeholders})
            ON CONFLICT (account_id) DO UPDATE SET
                {updates},
                consent_recorded_at = current_timestamp,
                updated_at = current_timestamp
            """,
            params,
        )


def get_plan(conn, account_id: str) -> dict | None:
    """Return saved answers, the generated strategies, and the account's selection."""
    with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
        row = cur.execute(
            "SELECT * FROM quiz.plans WHERE account_id = %s",
            (account_id,),
        ).fetchone()
    if row is None:
        return None
    return {
        "answers": {name: row[name] for name in ANSWER_FIELDS},
        "routes": row["routes"],
        "selected_strategy_ids": row["selected_strategy_ids"],
        "consent_recorded_at": row["consent_recorded_at"],
        "updated_at": row["updated_at"],
    }


if __name__ == "__main__":
    init_schema()
    print("Quiz schema initialized.")
