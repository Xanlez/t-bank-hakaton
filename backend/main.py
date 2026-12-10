from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.exc import OperationalError, TimeoutError as PoolTimeout
from sqlalchemy.orm import sessionmaker

from .api import assistant, auth, internships, pages, routes
from .config import DIST
from .db.session import DatabaseSession, create_database_engine, prepare_database


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = create_database_engine()
    try:
        prepare_database(engine)
        app.state.session_factory = sessionmaker(bind=engine, expire_on_commit=False)
        yield
    finally:
        engine.dispose()


app = FastAPI(title="Т-Будущее", lifespan=lifespan)


@app.exception_handler(OperationalError)
@app.exception_handler(PoolTimeout)
async def database_unavailable(request: Request, error: OperationalError | PoolTimeout):
    return JSONResponse({"detail": "Хранилище временно недоступно. Попробуй ещё раз."}, status_code=503)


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
app.include_router(assistant.router)
app.include_router(internships.router)
app.include_router(routes.router)
app.include_router(pages.router)

if (DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")
