from fastapi import APIRouter, HTTPException, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import FileResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..config import DIST

router = APIRouter(include_in_schema=False)


async def not_found(request: Request, error: StarletteHTTPException):
    accept = request.headers.get("accept", "*/*")
    accepts_document = accept == "*/*" or "text/html" in accept
    namespace = request.url.path.strip("/").split("/", 1)[0]
    index = DIST / "index.html"
    if (request.method in {"GET", "HEAD"} and accepts_document
            and namespace not in {"api", "assets"}
            and request.scope.get("endpoint") is None and index.is_file()):
        return FileResponse(index, status_code=404, headers={"Cache-Control": "no-cache", "X-Robots-Tag": "noindex"})
    return await http_exception_handler(request, error)


@router.get("/route.webp")
def hero():
    return FileResponse(DIST / "route.webp", media_type="image/webp")


@router.get("/")
@router.get("/anketa")
def frontend():
    if not (DIST / "index.html").is_file():
        raise HTTPException(404, "Собери фронтенд или запусти Vite.")
    return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})


@router.get("/privacy")
@router.get("/consent")
@router.get("/cookies")
def policy_document():
    response = frontend()
    response.headers["X-Robots-Tag"] = "noindex"
    return response


@router.get("/vuz/ege")
def ege_page():
    return frontend()


@router.get("/vuz")
@router.get("/vuz/{university_id}")
@router.get("/spo")
def universities_page(university_id: str | None = None):
    return frontend()
