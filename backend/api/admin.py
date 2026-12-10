from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select

from ..db.models import Account
from ..db.admin_models import CatalogImport, ManualOrganization
from ..db.session import DatabaseSession
from ..schemas.admin import CatalogKind, CatalogSource, OrganizationInput, RoleInput
from ..services.admin_catalog import organizations, queue_import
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
    query = select(Account.email, Account.role).where(Account.email.contains(q.strip().casefold(), autoescape=True))
    rows = db.execute(query.order_by(Account.email).offset((page - 1) * 25).limit(26)).mappings().all()
    return {"items": [dict(row) for row in rows[:25]], "has_next": len(rows) > 25}


@router.put("/users/role", dependencies=write_dependencies)
def update_role(fields: RoleInput, db: DatabaseSession, admin: Admin):
    account = change_role(db, fields.email, fields.role, actor_id=admin.id)
    db.commit()
    return {"email": account.email, "role": account.role}


@router.get("/catalog/{kind}")
def catalog(kind: CatalogKind, db: DatabaseSession, admin: Admin,
            q: Annotated[str, Query(max_length=250)] = "",
            city: Annotated[str, Query(max_length=250)] = "",
            region: Annotated[str, Query(max_length=250)] = "",
            source: CatalogSource | None = None,
            page: Annotated[int, Query(ge=1, le=10000)] = 1):
    return organizations(db, kind, q, city, region, source, page)


@router.post("/catalog/{kind}", status_code=201, dependencies=write_dependencies)
def add_organization(kind: CatalogKind, fields: OrganizationInput, db: DatabaseSession, admin: Admin):
    organization = ManualOrganization(kind=kind, **fields.model_dump(mode="json"))
    db.add(organization)
    db.commit()
    return {"id": organization.id}


def import_details(job: CatalogImport) -> dict:
    return {field: getattr(job, field) for field in (
        "id", "status", "progress_percent", "requested_by", "created_at", "started_at", "finished_at", "log",
    )}


@router.get("/imports/{kind}")
def import_history(kind: CatalogKind, db: DatabaseSession, admin: Admin):
    jobs = db.scalars(select(CatalogImport).where(CatalogImport.kind == kind)
                      .order_by(CatalogImport.created_at.desc(), CatalogImport.id.desc()).limit(30))
    return {"jobs": [import_details(job) for job in jobs]}


@router.post("/imports/{kind}", status_code=202, dependencies=write_dependencies)
def start_import(kind: CatalogKind, db: DatabaseSession, admin: Admin):
    return import_details(queue_import(db, kind, admin.email))
