import os
from collections.abc import Iterator
from time import time
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import Engine, create_engine, delete, func, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from ..config import AUTH_WINDOW_SECONDS
from .models import AuthAttempt, Base, LoginSession, Onboarding, TemporaryOnboarding, UserOnboarding


PROFILE_COLUMNS = {"skill_math", "skill_algorithms", "skill_programming", "skill_english", "exams_passed"}


def expired_onboardings():
    return delete(TemporaryOnboarding).where(TemporaryOnboarding.expires_at <= func.clock_timestamp())


def create_database_engine(database_url: str | None = None) -> Engine:
    url = make_url(database_url or os.environ["DATABASE_URL"])
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+psycopg")
    return create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 3})


def prepare_database(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(select(func.pg_advisory_xact_lock(84730219)))
        tables = inspect(connection)
        if tables.has_table("profiles") and not tables.has_table(UserOnboarding.__tablename__):
            connection.exec_driver_sql("ALTER TABLE profiles RENAME TO user_onboardings")
        Base.metadata.create_all(connection)

        # The earliest schema did not store route snapshots or consent metadata.
        columns = {column["name"] for column in inspect(connection).get_columns(UserOnboarding.__tablename__)}
        if not {"route_plan", "consent_version", "consent_recorded_at"} <= columns:
            connection.exec_driver_sql(
                """
                ALTER TABLE user_onboardings
                    ADD COLUMN IF NOT EXISTS route_plan jsonb,
                    ADD COLUMN IF NOT EXISTS consent_version text,
                    ADD COLUMN IF NOT EXISTS consent_recorded_at timestamptz
                """
            )

        # Answers moved to the onboarding table, so this table keeps only the plan for new accounts.
        answers = next(column for column in inspect(connection).get_columns(UserOnboarding.__tablename__) if column["name"] == "answers")
        if not answers["nullable"]:
            connection.exec_driver_sql("ALTER TABLE user_onboardings ALTER COLUMN answers DROP NOT NULL")

        # Skills and exams moved from the questionnaire to the profile, so they can stay empty.
        for column in inspect(connection).get_columns(Onboarding.__tablename__):
            if column["name"] in PROFILE_COLUMNS and not column["nullable"]:
                connection.exec_driver_sql(f'ALTER TABLE onboarding ALTER COLUMN {column["name"]} DROP NOT NULL')

        for model in (LoginSession, AuthAttempt):
            for index in model.__table__.indexes:
                index.create(connection, checkfirst=True)

        connection.execute(delete(LoginSession).where(LoginSession.expires_at <= func.now()))
        connection.execute(delete(AuthAttempt).where(AuthAttempt.window_start < int(time()) // AUTH_WINDOW_SECONDS))
        connection.execute(expired_onboardings())


def database_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


DatabaseSession = Annotated[Session, Depends(database_session)]
