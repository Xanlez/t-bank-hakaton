"""Persistence for temporary and saved onboarding data."""

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..models.onboarding import TemporaryOnboarding, UserOnboarding


def remove_draft(db: Session, token_hash: bytes) -> None:
    db.execute(delete(TemporaryOnboarding).where(TemporaryOnboarding.token_hash == token_hash))


def active_draft(db: Session, token_hash: bytes, *, lock: bool = False) -> TemporaryOnboarding | None:
    query = select(TemporaryOnboarding).where(
        TemporaryOnboarding.token_hash == token_hash,
        TemporaryOnboarding.expires_at > func.clock_timestamp(),
    )
    return db.scalar(query.with_for_update() if lock else query)


def save_from_draft(db: Session, account_id: int, draft: TemporaryOnboarding, plan: dict) -> UserOnboarding:
    statement = insert(UserOnboarding).values(
        account_id=account_id,
        answers=draft.answers,
        route_plan=plan,
        consent_version=draft.consent_version,
        consent_recorded_at=draft.consent_recorded_at,
    )
    return db.scalars(statement.on_conflict_do_update(
        index_elements=[UserOnboarding.account_id],
        set_={
            "answers": statement.excluded.answers,
            "route_plan": statement.excluded.route_plan,
            "consent_version": statement.excluded.consent_version,
            "consent_recorded_at": statement.excluded.consent_recorded_at,
            "updated_at": func.now(),
        },
    ).returning(UserOnboarding), execution_options={"populate_existing": True}).one()


def saved_onboarding(db: Session, account_id: int, *, lock: bool = False) -> UserOnboarding | None:
    query = select(UserOnboarding).where(UserOnboarding.account_id == account_id)
    return db.scalar(query.with_for_update() if lock else query)
