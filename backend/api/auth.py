from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy.orm import Session

from ..config import COOKIE_NAME, ONBOARDING_COOKIE_NAME, SECURE_COOKIE, SESSION_SECONDS
from ..db.models.accounts import Account
from ..db.session import DatabaseSession
from ..schemas.auth import Credentials
from ..schemas.routes import OnboardingSelection
from ..services.auth import account_response, auth_limit_exceeded, authenticate, create_account, issue_session, revoke_session
from ..services.onboarding import claim_onboarding, clear_onboarding_cookie, revoke_draft
from .dependencies import SessionAccount, write_dependencies


router = APIRouter(prefix="/api")


def check_auth_limit(db: Session, request: Request, email: str) -> None:
    host = request.client.host if request.client else "unknown"
    if auth_limit_exceeded(db, host, email):
        raise HTTPException(429, "Слишком много попыток. Попробуй через несколько минут.")


def open_session(db: Session, request: Request, response: Response, account: Account, selection: OnboardingSelection | None):
    saved = account.onboarding if selection is None else claim_onboarding(
        db, account.id, request.cookies.get(ONBOARDING_COOKIE_NAME), selection,
    )
    token = issue_session(db, account, request.cookies.get(COOKIE_NAME))
    db.commit()
    if selection is not None:
        clear_onboarding_cookie(response)
    response.set_cookie(COOKIE_NAME, token, max_age=SESSION_SECONDS, httponly=True, secure=SECURE_COOKIE, samesite="lax")
    return account_response(db, account, saved)


@router.get("/session")
def session(account: SessionAccount, db: DatabaseSession):
    if account is None:
        return {"account": None}
    return account_response(db, account, account.onboarding)


@router.post("/register", status_code=201, dependencies=write_dependencies)
def register(credentials: Credentials, request: Request, response: Response, db: DatabaseSession):
    if len(credentials.password) < 10:
        raise HTTPException(422, "Пароль должен содержать минимум 10 символов.")
    email = credentials.email.casefold()
    check_auth_limit(db, request, email)
    account = create_account(db, email, credentials.password)
    if account is None:
        raise HTTPException(409, "Аккаунт с этой почтой уже есть. Попробуй войти.")
    return open_session(db, request, response, account, credentials.onboarding)


@router.post("/login", dependencies=write_dependencies)
def login(credentials: Credentials, request: Request, response: Response, db: DatabaseSession):
    email = credentials.email.casefold()
    check_auth_limit(db, request, email)
    account = authenticate(db, email, credentials.password)
    if account is None:
        raise HTTPException(401, "Проверь почту и пароль.")
    return open_session(db, request, response, account, credentials.onboarding)


@router.post("/logout", dependencies=write_dependencies)
def logout(request: Request, response: Response, db: DatabaseSession):
    revoke_session(db, request.cookies.get(COOKIE_NAME))
    revoke_draft(db, request.cookies.get(ONBOARDING_COOKIE_NAME))
    db.commit()
    clear_onboarding_cookie(response)
    response.delete_cookie(COOKIE_NAME, httponly=True, secure=SECURE_COOKIE, samesite="lax")
    return {"account": None}
