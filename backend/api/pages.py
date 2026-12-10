from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from ..config import DIST


router = APIRouter(include_in_schema=False)


@router.get("/route.webp")
def hero():
    return FileResponse(DIST / "route.webp", media_type="image/webp")


@router.get("/")
@router.get("/anketa")
@router.get("/assistant")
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
