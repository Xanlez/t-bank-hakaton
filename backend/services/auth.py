from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe
from time import time

from pwdlib import PasswordHash
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, joinedload

from ..config import AUTH_WINDOW_SECONDS, SESSION_SECONDS
from ..db.models import Account, AuthAttempt, LoginSession, UserOnboarding
from .onboarding import saved_answers


PASSWORDS = PasswordHash.recommended()
DUMMY_HASH = PASSWORDS.hash(token_urlsafe(32))


def create_account(db: Session, email: str, password: str) -> Account | None:
    statement = insert(Account).values(email=email, password_hash=PASSWORDS.hash(password))
    statement = statement.on_conflict_do_nothing(index_elements=[Account.email]).returning(Account)
    return db.scalars(statement).one_or_none()


def authenticate(db: Session, email: str, password: str) -> Account | None:
    account = db.scalar(select(Account).options(joinedload(Account.onboarding)).where(Account.email == email))
    if PASSWORDS.verify(password, account.password_hash if account else DUMMY_HASH):
        return account
    return None


def account_for_token(db: Session, token: str | None) -> Account | None:
    if not token or len(token) != 43:
        return None
    return db.scalar(
        select(Account)
        .join(LoginSession)
        .options(joinedload(Account.onboarding))
        .where(LoginSession.token_hash == sha256(token.encode()).digest(), LoginSession.expires_at > func.now())
    )


def revoke_session(db: Session, token: str | None) -> None:
    if token:
        db.execute(delete(LoginSession).where(LoginSession.token_hash == sha256(token.encode()).digest()))


def issue_session(db: Session, account: Account, previous_token: str | None) -> str:
    token = token_urlsafe(32)
    revoke_session(db, previous_token)
    db.add(LoginSession(
        token_hash=sha256(token.encode()).digest(),
        account_id=account.id,
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=SESSION_SECONDS),
    ))
    return token


def auth_limit_exceeded(db: Session, host: str, email: str) -> bool:
    window = int(time()) // AUTH_WINDOW_SECONDS
    limits = ((f"client:{host}", 150), (f"email:{email}", 12))

    # Commit failed attempts as well, independently of the authentication result.
    with db.begin():
        db.execute(delete(AuthAttempt).where(AuthAttempt.window_start < window - 1))
        exceeded = False
        for key, maximum in limits:
            statement = insert(AuthAttempt).values(bucket=sha256(key.encode()).digest(), window_start=window, attempts=1)
            statement = statement.on_conflict_do_update(
                index_elements=[AuthAttempt.bucket, AuthAttempt.window_start],
                set_={"attempts": AuthAttempt.attempts + 1},
            ).returning(AuthAttempt.attempts)
            attempts = db.execute(statement).scalar_one()
            exceeded = exceeded or attempts > maximum
    return exceeded


def account_response(db: Session, account: Account, saved: UserOnboarding | None):
    return {"account": {
        "email": account.email,
        "answers": saved_answers(db, account.id),
        "plan": saved.route_plan if saved else None,
    }}
