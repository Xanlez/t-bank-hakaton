from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request

from ..config import COOKIE_NAME
from ..db.models.accounts import Account
from ..db.session import DatabaseSession
from ..services.auth import account_for_token


def require_browser_header(x_marshrut_request: Annotated[str | None, Header()] = None) -> None:
    # A cross-origin browser request with this header requires CORS permission.
    if x_marshrut_request != "1":
        raise HTTPException(403, "Обнови страницу и попробуй снова.")


write_dependencies = [Depends(require_browser_header)]


def session_account(request: Request, db: DatabaseSession) -> Account | None:
    return account_for_token(db, request.cookies.get(COOKIE_NAME))


SessionAccount = Annotated[Account | None, Depends(session_account)]
