import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.exc import OperationalError, SQLAlchemyError, TimeoutError as PoolTimeout
from sqlalchemy.orm import sessionmaker
from starlette.concurrency import run_in_threadpool

from .api import admin, auth, pages, routes
from .config import DIST
from .db.session import DatabaseSession, create_database_engine, expired_onboardings, prepare_database
from .services.admin_roles import bootstrap_admin


logger = logging.getLogger(__name__)


def purge_expired_onboardings(engine):
    with engine.begin() as connection:
        connection.execute(expired_onboardings())


async def onboarding_cleanup(engine):
    while True:
        await asyncio.sleep(60)
        try:
            await run_in_threadpool(purge_expired_onboardings, engine)
        except SQLAlchemyError:
            logger.warning("Не удалось удалить просроченные онбординги. Повторим через минуту.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = create_database_engine()
    try:
        prepare_database(engine)
        app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
        with app.state.session_factory.begin() as db:
            bootstrap_admin(db)
        cleanup = asyncio.create_task(onboarding_cleanup(engine))
        try:
            yield
        finally:
            cleanup.cancel()
            with suppress(asyncio.CancelledError):
                await cleanup
    finally:
        engine.dispose()


app = FastAPI(title="Т-Будущее", lifespan=lifespan)
app.add_exception_handler(404, pages.not_found)


@app.exception_handler(OperationalError)
@app.exception_handler(PoolTimeout)
async def database_unavailable(request: Request, error: OperationalError | PoolTimeout):
    return JSONResponse({"detail": "Хранилище временно недоступно. Попробуй ещё раз."}, status_code=503)


@app.exception_handler(RequestValidationError)
async def invalid_request(_request: Request, error: RequestValidationError):
    # Pydantic echoes the submitted value in "input"; never return credentials or PII.
    details = [
        {
            "loc": list(item.get("loc", ())),
            "msg": item.get("msg", ""),
            "type": item.get("type", "value_error"),
        }
        for item in error.errors()
    ]
    return JSONResponse({"detail": details}, status_code=422)


@app.middleware("http")
async def prevent_api_caching(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/health", include_in_schema=False)
def health(db: DatabaseSession):
    db.execute(select(1))
    return {"status": "ok"}


app.include_router(auth.router)
app.include_router(admin.router)
app.include_router(routes.router)
app.include_router(pages.router)

if (DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")
