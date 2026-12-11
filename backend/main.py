from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.exc import OperationalError, TimeoutError as PoolTimeout

from .api import admin, assistant, auth, colleges, internships, interview, pages, profile, routes, universities
from .config import DIST
from .db.session import DatabaseSession
from .lifecycle import lifespan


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
app.include_router(assistant.router)
app.include_router(internships.router)
app.include_router(interview.router)
app.include_router(routes.router)
app.include_router(profile.router)
app.include_router(universities.router)
app.include_router(colleges.router)
app.include_router(pages.router)

if (DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")
