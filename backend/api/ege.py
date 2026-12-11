"""HTTP-эндпоинты подбора специальностей по баллам ЕГЭ."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from ..db.session import DatabaseSession
from ..schemas.ege import EgeSelectionRequest, EgeSpecialtyRequest
from ..services import ege_lookup
from .dependencies import write_dependencies

router = APIRouter(prefix="/api/ege", tags=["ege"])

UNAVAILABLE = "Подбор временно недоступен: Госуслуги не отвечают. Попробуй ещё раз через минуту."


def _validated_subjects(db, payload: EgeSelectionRequest) -> tuple[list[dict], int]:
    try:
        known, year, _, _ = ege_lookup.get_subjects(db)
    except ege_lookup.EgeSourceError as error:
        raise HTTPException(502, UNAVAILABLE) from error
    known_ids = {item["id"] for item in known}
    if any(item.id not in known_ids for item in payload.subjects):
        raise HTTPException(422, "Неизвестный предмет ЕГЭ.")
    return [{"id": item.id, "score": item.score} for item in payload.subjects], year


def _mark_local(db, universities: list[dict]) -> None:
    ids = [item["id"] for item in universities]
    if not ids:
        return
    try:
        local_ids = set(db.execute(
            text("select id from vuznavigator.organizations where id = any(:ids)"),
            {"ids": ids},
        ).scalars().all())
    except SQLAlchemyError:
        db.rollback()
        local_ids = set()
    for item in universities:
        item["local"] = item["id"] in local_ids


@router.get("/meta")
def ege_meta(db: DatabaseSession):
    try:
        subjects, year, cached, stale = ege_lookup.get_subjects(db)
    except ege_lookup.EgeSourceError as error:
        raise HTTPException(502, UNAVAILABLE) from error
    return {
        "year": year,
        "subjects": subjects,
        "cached": cached,
        "stale": stale,
    }


@router.post("/specialties", dependencies=write_dependencies)
def ege_specialties(payload: EgeSelectionRequest, db: DatabaseSession):
    subjects, year = _validated_subjects(db, payload)
    try:
        items, cached, stale = ege_lookup.find_specialties(db, year, subjects, payload.points_type)
    except ege_lookup.EgeSourceError as error:
        raise HTTPException(502, UNAVAILABLE) from error
    return {
        "year": year,
        "points_type": payload.points_type,
        "items": items,
        "total": len(items),
        "cached": cached,
        "stale": stale,
    }


@router.post("/specialty", dependencies=write_dependencies)
def ege_specialty(payload: EgeSpecialtyRequest, db: DatabaseSession):
    subjects, year = _validated_subjects(db, payload)
    try:
        entrance, universities, cached, stale = ege_lookup.find_specialty(
            db,
            year,
            payload.okso_code,
            payload.education_level,
            subjects,
            payload.points_type,
        )
    except ege_lookup.EgeSourceError as error:
        raise HTTPException(502, UNAVAILABLE) from error
    _mark_local(db, universities)
    return {
        "year": year,
        "okso_code": payload.okso_code,
        "education_level": payload.education_level,
        "points_type": payload.points_type,
        "entrance_subjects": entrance,
        "universities": universities,
        "total": len(universities),
        "cached": cached,
        "stale": stale,
    }
