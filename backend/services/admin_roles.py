"""Manage administrator roles using existing accounts."""

import argparse
import logging
import os

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..db.models import Account, LoginSession
from ..db.session import create_database_engine, prepare_database
from ..schemas.auth import Credentials
from .auth import PASSWORDS, create_account


logger = logging.getLogger(__name__)


def bootstrap_admin(db: Session) -> None:
    email = os.getenv("ADMIN_EMAIL", "").strip()
    password = os.getenv("ADMIN_PASSWORD", "")
    if not email and not password:
        return
    try:
        credentials = Credentials(email=email, password=password)
    except ValidationError:
        logger.warning("Базовый администратор не создан. Проверь ADMIN_EMAIL и ADMIN_PASSWORD.")
        return
    if len(password) < 16:
        logger.warning("Базовый администратор не создан. ADMIN_PASSWORD должен содержать не менее 16 символов.")
        return

    email = credentials.email.casefold()
    sync_existing = os.getenv("ADMIN_BOOTSTRAP_SYNC_EXISTING", "").lower() == "true"
    if sync_existing:
        db.execute(select(func.pg_advisory_xact_lock(40351972)))
    query = select(Account).where(Account.email == email)
    if sync_existing:
        query = query.with_for_update()
    account = db.scalar(query)
    if account is not None:
        if sync_existing:
            if not PASSWORDS.verify(password, account.password_hash):
                account.password_hash = PASSWORDS.hash(password)
                db.execute(delete(LoginSession).where(LoginSession.account_id == account.id))
            account.role = "admin"
        elif account.role != "admin":
            logger.warning("Аккаунт с ADMIN_EMAIL уже существует. Назначь роль через admin_roles grant.")
        return

    account = create_account(db, email, password)
    if account is not None:
        account.role = "admin"


def change_role(db: Session, email: str, role: str, *, actor_id: int | None = None) -> Account:
    db.execute(select(func.pg_advisory_xact_lock(40351972)))
    if actor_id is not None:
        actor_role = db.scalar(select(Account.role).where(Account.id == actor_id))
        if actor_role != "admin":
            raise HTTPException(403, "Требуются права администратора.")
    account = db.scalar(select(Account).where(Account.email == email.strip().casefold()).execution_options(populate_existing=True))
    if account is None:
        raise HTTPException(404, "Аккаунт с такой почтой не найден.")
    if account.role == "admin" and role == "user":
        count = db.scalar(select(func.count()).select_from(Account).where(Account.role == "admin"))
        if count == 1:
            raise HTTPException(409, "Нельзя снять роль у последнего администратора.")
    account.role = role
    return account


def main() -> None:
    parser = argparse.ArgumentParser(description="Назначить или снять роль администратора существующего аккаунта.")
    parser.add_argument("action", choices=("grant", "revoke"))
    parser.add_argument("email")
    args = parser.parse_args()
    engine = create_database_engine()
    try:
        prepare_database(engine)
        with Session(engine) as db, db.begin():
            change_role(db, args.email, "admin" if args.action == "grant" else "user")
    except HTTPException as error:
        raise SystemExit(error.detail) from None
    finally:
        engine.dispose()
    print("Роль обновлена.")


if __name__ == "__main__":
    main()
