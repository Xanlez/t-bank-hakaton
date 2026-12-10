from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe
from time import time

from pwdlib import PasswordHash
from sqlalchemy.orm import Session

from ..config import AUTH_WINDOW_SECONDS, SESSION_SECONDS
from ..db.crud import accounts
from ..db.models.accounts import Account
from ..db.models.onboarding import UserOnboarding
from .onboarding import saved_answers


PASSWORDS = PasswordHash.recommended()
DUMMY_HASH = PASSWORDS.hash(token_urlsafe(32))


def create_account(db: Session, email: str, password: str) -> Account | None:
    return accounts.create_account(db, email, PASSWORDS.hash(password))


def authenticate(db: Session, email: str, password: str) -> Account | None:
    account = accounts.account_by_email(db, email, with_onboarding=True)
    if PASSWORDS.verify(password, account.password_hash if account else DUMMY_HASH):
        return account
    return None


def account_for_token(db: Session, token: str | None) -> Account | None:
    if not token or len(token) != 43:
        return None
    return accounts.account_by_session(db, sha256(token.encode()).digest())


def revoke_session(db: Session, token: str | None) -> None:
    if token:
        accounts.remove_session(db, sha256(token.encode()).digest())


def issue_session(db: Session, account: Account, previous_token: str | None) -> str:
    token = token_urlsafe(32)
    revoke_session(db, previous_token)
    accounts.add_session(
        db, account.id, sha256(token.encode()).digest(),
        datetime.now(timezone.utc) + timedelta(seconds=SESSION_SECONDS),
    )
    return token


def auth_limit_exceeded(db: Session, host: str, email: str) -> bool:
    window = int(time()) // AUTH_WINDOW_SECONDS
    limits = ((f"client:{host}", 150), (f"email:{email}", 12))

    # Commit failed attempts as well, independently of the authentication result.
    with db.begin():
        accounts.prune_login_attempts(db, window - 1)
        exceeded = False
        for key, maximum in limits:
            attempts = accounts.record_login_attempt(db, sha256(key.encode()).digest(), window)
            exceeded = exceeded or attempts > maximum
    return exceeded


def account_response(db: Session, account: Account, saved: UserOnboarding | None):
    return {"account": {
        "email": account.email,
        "role": account.role,
        "answers": saved_answers(db, account.id) or (saved.answers if saved else None),
        "plan": saved.route_plan if saved else None,
    }}
