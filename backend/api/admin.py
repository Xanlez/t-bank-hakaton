from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from ..db.crud.accounts import list_accounts
from ..db.crud.catalog import create_organization, organizations
from ..db.crud.catalog_imports import import_history, queue_import
from ..db.models.accounts import Account
from ..db.session import DatabaseSession
from ..schemas.admin import (
    CatalogKind, CatalogPage, CatalogSource, ImportHistory, ImportRequest, ImportResult, OrganizationInput, RoleInput,
)
from ..services.admin_roles import change_role
from .dependencies import SessionAccount, write_dependencies


router = APIRouter(prefix="/api/admin", include_in_schema=False)


def require_admin(account: SessionAccount) -> Account:
    if account is None:
        raise HTTPException(401, "Войди в аккаунт.")
    if account.role != "admin":
        raise HTTPException(403, "Требуются права администратора.")
    return account


Admin = Annotated[Account, Depends(require_admin)]


@router.get("/users")
def users(db: DatabaseSession, admin: Admin, q: Annotated[str, Query(max_length=254)] = "",
          page: Annotated[int, Query(ge=1, le=10000)] = 1):
    return list_accounts(db, q, page)


@router.put("/users/role", dependencies=write_dependencies)
def update_role(fields: RoleInput, db: DatabaseSession, admin: Admin):
    account = change_role(db, fields.email, fields.role, actor_id=admin.id)
    db.commit()
    return {"email": account.email, "role": account.role}


@router.get("/catalog/{kind}", response_model=CatalogPage)
def catalog(kind: CatalogKind, db: DatabaseSession, admin: Admin,
            q: Annotated[str, Query(max_length=250)] = "",
            city: Annotated[str, Query(max_length=250)] = "",
            region: Annotated[str, Query(max_length=250)] = "",
            source: CatalogSource | None = None,
            page: Annotated[int, Query(ge=1, le=10000)] = 1):
    return organizations(db, kind, q, city, region, source, page)


@router.post("/catalog/{kind}", status_code=201, dependencies=write_dependencies)
def add_organization(kind: CatalogKind, fields: OrganizationInput, db: DatabaseSession, admin: Admin):
    organization = create_organization(db, kind, fields)
    db.commit()
    return {"id": organization.id}


@router.get("/imports/{kind}", response_model=ImportHistory)
def history(kind: CatalogKind, db: DatabaseSession, admin: Admin):
    return {"jobs": import_history(db, kind)}


@router.post("/imports/{kind}", response_model=ImportResult, status_code=202, dependencies=write_dependencies)
def start_import(kind: CatalogKind, db: DatabaseSession, admin: Admin, fields: ImportRequest | None = None):
    campaign_year = fields.campaign_year if fields else None
    if kind == "vuz":
        campaign_year = campaign_year or date.today().year
    elif campaign_year is not None:
        raise HTTPException(422, "Год приёмной кампании указывается только для вузов.")
    job = queue_import(db, kind, admin.email, campaign_year)
    if job.campaign_year != campaign_year:
        raise HTTPException(409, "Уже выполняется импорт за другой год.")
    db.commit()
    return job
