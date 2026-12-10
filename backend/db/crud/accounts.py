"""Account, session and login-attempt persistence."""

from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, joinedload

from ..models.accounts import Account, AuthAttempt, LoginSession


PAGE_SIZE = 25


def create_account(db: Session, email: str, password_hash: str) -> Account | None:
    statement = insert(Account).values(email=email, password_hash=password_hash)
    statement = statement.on_conflict_do_nothing(index_elements=[Account.email]).returning(Account)
    return db.scalars(statement).one_or_none()


def account_by_email(db: Session, email: str, *, with_onboarding: bool = False, lock: bool = False) -> Account | None:
    query = select(Account).where(Account.email == email)
    if with_onboarding:
        query = query.options(joinedload(Account.onboarding))
    if lock:
        query = query.with_for_update()
    return db.scalar(query.execution_options(populate_existing=True))


def account_by_session(db: Session, token_hash: bytes) -> Account | None:
    return db.scalar(
        select(Account)
        .join(LoginSession)
        .options(joinedload(Account.onboarding))
        .where(LoginSession.token_hash == token_hash, LoginSession.expires_at > func.now())
    )


def add_session(db: Session, account_id: int, token_hash: bytes, expires_at: datetime) -> None:
    db.add(LoginSession(account_id=account_id, token_hash=token_hash, expires_at=expires_at))


def remove_session(db: Session, token_hash: bytes) -> None:
    db.execute(delete(LoginSession).where(LoginSession.token_hash == token_hash))


def remove_account_sessions(db: Session, account_id: int) -> None:
    db.execute(delete(LoginSession).where(LoginSession.account_id == account_id))


def prune_login_attempts(db: Session, before_window: int) -> None:
    db.execute(delete(AuthAttempt).where(AuthAttempt.window_start < before_window))


def record_login_attempt(db: Session, bucket: bytes, window: int) -> int:
    statement = insert(AuthAttempt).values(bucket=bucket, window_start=window, attempts=1)
    statement = statement.on_conflict_do_update(
        index_elements=[AuthAttempt.bucket, AuthAttempt.window_start],
        set_={"attempts": AuthAttempt.attempts + 1},
    ).returning(AuthAttempt.attempts)
    return db.execute(statement).scalar_one()


def list_accounts(db: Session, search: str, page: int) -> dict:
    query = (
        select(Account.email, Account.role)
        .where(Account.email.contains(search.strip().casefold(), autoescape=True))
        .order_by(Account.email)
        .offset((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE + 1)
    )
    rows = db.execute(query).mappings().all()
    return {"items": [dict(row) for row in rows[:PAGE_SIZE]], "has_next": len(rows) > PAGE_SIZE}
