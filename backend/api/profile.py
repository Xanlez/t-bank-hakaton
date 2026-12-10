from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from ..db.models import Account
from ..db.session import DatabaseSession
from ..schemas.profile import ProfileUpdate
from ..services.profile import profile_response, store_profile
from .dependencies import SessionAccount, write_dependencies


router = APIRouter(prefix="/api/profile")


def require_account(account: SessionAccount) -> Account:
    if account is None:
        raise HTTPException(401, "Войди, чтобы открыть профиль.")
    return account


CurrentAccount = Annotated[Account, Depends(require_account)]


@router.get("")
def read_profile(account: CurrentAccount, db: DatabaseSession):
    return profile_response(db, account)


@router.put("/details", dependencies=write_dependencies)
def save_details(profile: ProfileUpdate, account: CurrentAccount, db: DatabaseSession):
    store_profile(db, account.id, profile)
    return profile_response(db, account)
