"""Manage the HTTP application's database lifecycle."""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from starlette.concurrency import run_in_threadpool

from .db.retention import purge_expired_records
from .db.schema import prepare_database
from .db.session import create_database_engine
from .services.admin_roles import bootstrap_admin


logger = logging.getLogger(__name__)


def run_retention(engine: Engine) -> None:
    with engine.begin() as connection:
        purge_expired_records(connection)


async def cleanup_expired_records(engine: Engine) -> None:
    while True:
        await asyncio.sleep(60)
        try:
            await run_in_threadpool(run_retention, engine)
        except SQLAlchemyError:
            logger.warning("Не удалось удалить просроченные записи. Повторим через минуту.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = create_database_engine()
    try:
        prepare_database(engine)
        app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
        with app.state.session_factory.begin() as db:
            bootstrap_admin(db)
        cleanup = asyncio.create_task(cleanup_expired_records(engine))
        try:
            yield
        finally:
            cleanup.cancel()
            with suppress(asyncio.CancelledError):
                await cleanup
    finally:
        engine.dispose()
