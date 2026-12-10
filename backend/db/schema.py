"""Initialize the application schema and apply compatible startup migrations."""

from sqlalchemy import Engine, func, inspect, select

from .models.catalog import CatalogImport
from .models import Account, AuthAttempt, Base, LoginSession, Onboarding, UserOnboarding
from .retention import purge_expired_records


SCHEMA_LOCK = 84730219
PROFILE_COLUMNS = {"skill_math", "skill_algorithms", "skill_programming", "skill_english", "exams_passed"}


def prepare_database(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(select(func.pg_advisory_xact_lock(SCHEMA_LOCK)))
        tables = inspect(connection)
        if tables.has_table("profiles") and not tables.has_table(UserOnboarding.__tablename__):
            connection.exec_driver_sql("ALTER TABLE profiles RENAME TO user_onboardings")

        Base.metadata.create_all(connection)
        schema = inspect(connection)
        if "role" not in {column["name"] for column in schema.get_columns(Account.__tablename__)}:
            connection.exec_driver_sql(
                """ALTER TABLE accounts ADD COLUMN role text NOT NULL DEFAULT 'user'
                   CHECK (role IN ('user', 'admin'))"""
            )
        import_columns = {column["name"] for column in schema.get_columns(CatalogImport.__tablename__)}
        if "progress_percent" not in import_columns:
            connection.exec_driver_sql("ALTER TABLE catalog_imports ADD COLUMN progress_percent smallint")
        if "campaign_year" not in import_columns:
            connection.exec_driver_sql("ALTER TABLE catalog_imports ADD COLUMN campaign_year smallint")
            connection.execute(CatalogImport.__table__.update().where(CatalogImport.kind == "vuz").values(campaign_year=2026))

        # The earliest schema did not store route snapshots or consent metadata.
        columns = {column["name"] for column in schema.get_columns(UserOnboarding.__tablename__)}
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
        answers = next(column for column in schema.get_columns(UserOnboarding.__tablename__) if column["name"] == "answers")
        if not answers["nullable"]:
            connection.exec_driver_sql("ALTER TABLE user_onboardings ALTER COLUMN answers DROP NOT NULL")

        # Skills and exams moved from the questionnaire to the profile, so they can stay empty.
        for column in schema.get_columns(Onboarding.__tablename__):
            if column["name"] in PROFILE_COLUMNS and not column["nullable"]:
                connection.exec_driver_sql(f'ALTER TABLE onboarding ALTER COLUMN {column["name"]} DROP NOT NULL')

        for model in (LoginSession, AuthAttempt):
            for index in model.__table__.indexes:
                index.create(connection, checkfirst=True)

        purge_expired_records(connection)
