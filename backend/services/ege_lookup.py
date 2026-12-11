"""Подбор специальностей по баллам ЕГЭ через публичное API навигатора Госуслуг.

Госуслуги считают подбор на своей стороне, поэтому запросы проксируются, но
кэшируются в PostgreSQL и в памяти процесса. Один и тот же набор предметов и
баллов не отправляется на Госуслуги повторно, пока не истечёт срок кэша.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..db.models.ege import EgeLookupCache


logger = logging.getLogger(__name__)

API_HOST = os.environ.get("VUZ_NAVIGATOR_HOST", "https://www.gosuslugi.ru")
SUBJECTS_PATH = "/api/vuz-navigator/public/v1/{year}/subjects_ege_list"
FIND_OKSO_PATH = "/api/vuz-navigator/public/v1/{year}/find-okso"
FIND_ORGANIZATIONS_PATH = "/api/vuz-navigator/public/v1/{year}/find-organizations-okso"
ENTRANCE_TEST_PATH = "/api/vuz-navigator/public/v1/{year}/okso-entrance-test"

REQUEST_TIMEOUT = 15
PAGE_SIZE = 2000
SUBJECTS_TTL = 7 * 24 * 60 * 60
SELECTION_TTL = 24 * 60 * 60
DETAIL_TTL = 24 * 60 * 60
MEMORY_TTL = 10 * 60
YEAR_TTL = 60 * 60

EGE_LEVEL_IDS = {
    "Бакалавриат": 2,
    "Специалитет": 3,
    "Магистратура": 4,
    "Базовое высшее образование": 6,
    "Аспирантура": 7,
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json",
    "Referer": "https://www.gosuslugi.ru/vuznavigator",
    "Accept-Language": "ru",
}

_memory: dict[str, tuple[float, Any]] = {}
_memory_lock = threading.Lock()
_key_locks: dict[str, threading.Lock] = {}
_key_locks_lock = threading.Lock()
_year_cache: tuple[float, int] | None = None


class EgeSourceError(RuntimeError):
    """The public Gosuslugi endpoint is unavailable or returned invalid data."""


class EgeSourceNotFound(EgeSourceError):
    """The public endpoint has no data for the requested campaign year."""


def _request_json(path: str, payload: dict[str, Any] | None = None) -> Any:
    url = API_HOST + path
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        url,
        data=data,
        headers=HEADERS,
        method="POST" if data is not None else "GET",
    )
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            if error.code == 404:
                raise EgeSourceNotFound("Источник не нашёл данные за указанный год.") from error
            last_error = error
            if error.code not in {429, 500, 502, 503, 504}:
                break
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            last_error = error
        if attempt == 0:
            time.sleep(0.4)
    raise EgeSourceError("Госуслуги временно не отвечают.") from last_error


def _as_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _as_str(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _as_bool(value: Any) -> bool:
    return value is True


def _normalize_subjects(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, list):
        raise EgeSourceError("Источник вернул некорректный список предметов.")
    subjects = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        subject_id = _as_int(item.get("id"))
        name = _as_str(item.get("name"))
        if subject_id is not None and name:
            subjects.append({"id": subject_id, "name": name})
    if not subjects:
        raise EgeSourceError("Источник вернул пустой список предметов.")
    return subjects


def _fetch_subjects(year: int) -> list[dict[str, Any]]:
    return _normalize_subjects(_request_json(SUBJECTS_PATH.format(year=year)))


def _resolve_year(db: Session) -> int:
    global _year_cache
    now = time.time()
    if _year_cache and _year_cache[0] > now:
        return _year_cache[1]

    year = None
    try:
        value = db.execute(text("select value from vuznavigator.meta where key = 'year'")).scalar()
        year = _as_int(value)
    except SQLAlchemyError:
        db.rollback()

    if year is None:
        configured = _as_int(os.environ.get("VUZ_NAVIGATOR_YEAR"))
        year = configured or datetime.now().year

    _year_cache = (now + YEAR_TTL, year)
    return year


def _subject_list(db: Session) -> tuple[list[dict[str, Any]], int, bool, bool]:
    year = _resolve_year(db)

    def fetch() -> dict[str, Any]:
        try:
            return {"year": year, "subjects": _fetch_subjects(year)}
        except EgeSourceNotFound:
            if year <= 2020:
                raise
            fallback = year - 1
            return {"year": fallback, "subjects": _fetch_subjects(fallback)}

    payload, cached, stale = _get_or_fetch(db, f"subjects:{year}", SUBJECTS_TTL, fetch)
    if not isinstance(payload, dict) or not isinstance(payload.get("subjects"), list):
        raise EgeSourceError("Источник вернул некорректный список предметов.")
    actual_year = _as_int(payload.get("year")) or year
    return payload["subjects"], actual_year, cached, stale


def get_subjects(db: Session) -> tuple[list[dict[str, Any]], int, bool, bool]:
    return _subject_list(db)


def _cache_key(kind: str, year: int, payload: dict[str, Any]) -> str:
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return f"{kind}:{year}:{digest}"


def _selection_payload(subjects: list[dict[str, Any]], points_type: str) -> dict[str, Any]:
    return {
        "isPassingGrade": points_type == "passing",
        "educationalLoan": False,
        "isIt": False,
        "oksoCodes": [],
        "subjectsEgeIds": [{"id": item["id"], "mark": item["score"]} for item in subjects],
        "regionIds": [],
        "orgIds": [],
        "educationLevels": [],
        "withoutAEE": False,
        "withoutPortfolio": False,
        "withoutMedicalExamination": False,
        "onlyForSpo": False,
        "onlyForVo": False,
        "forForeigners": False,
        "onlyCitizensRf": False,
        "withoutPreviewTours": False,
    }


def _normalize_specialties(payload: Any) -> list[dict[str, Any]]:
    content = payload.get("content") if isinstance(payload, dict) else payload
    if not isinstance(content, list):
        raise EgeSourceError("Источник вернул некорректный список специальностей.")
    items = []
    for item in content:
        if not isinstance(item, dict):
            continue
        specialty_id = _as_int(item.get("id"))
        code = _as_str(item.get("code"))
        name = _as_str(item.get("name"))
        if specialty_id is None or not code or not name:
            continue
        items.append({
            "id": specialty_id,
            "code": code,
            "name": name,
            "level_id": _as_int(item.get("educationLevelId")),
            "level": _as_str(item.get("educationLevelName")),
            "is_it": _as_bool(item.get("isIt")),
            "popular": _as_bool(item.get("popularity")),
            "educational_loan": _as_bool(item.get("educationalLoan")),
        })
    return items


def find_specialties(
    db: Session,
    year: int,
    subjects: list[dict[str, Any]],
    points_type: str,
) -> tuple[list[dict[str, Any]], bool, bool]:
    body = _selection_payload(subjects, points_type)
    url = (
        FIND_OKSO_PATH.format(year=year)
        + f"?page=0&size={PAGE_SIZE}&sort=popularity,desc&sort=name,asc"
    )
    payload, cached, stale = _get_or_fetch(
        db,
        _cache_key("specialties", year, body),
        SELECTION_TTL,
        lambda: _normalize_specialties(_request_json(url, body)),
    )
    if not isinstance(payload, list):
        raise EgeSourceError("Источник вернул некорректный список специальностей.")
    return payload, cached, stale


def _normalize_entrance_subjects(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, list):
        return []
    subjects = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        subject_id = _as_int(item.get("id"))
        name = _as_str(item.get("name"))
        if subject_id is not None and name:
            subjects.append({"id": subject_id, "name": name})
    return subjects


def _normalize_universities(payload: Any) -> list[dict[str, Any]]:
    content = payload.get("content") if isinstance(payload, dict) else payload
    if not isinstance(content, list):
        raise EgeSourceError("Источник вернул некорректный список вузов.")
    universities = []
    for item in content:
        if not isinstance(item, dict):
            continue
        organization_id = _as_int(item.get("organizationId"))
        name = (
            _as_str(item.get("humanReadableTitle"))
            or _as_str(item.get("shortTitle"))
            or _as_str(item.get("fullTitle"))
        )
        if organization_id is None or not name:
            continue
        branch = item.get("filial")
        universities.append({
            "id": organization_id,
            "name": name,
            "short_title": _as_str(item.get("shortTitle")),
            "full_title": _as_str(item.get("fullTitle")),
            "city": _as_str(item.get("city")),
            "region": _as_str(item.get("regionName")),
            "is_state": _as_bool(item.get("state")),
            "is_branch": bool(branch),
            "hostel": _as_bool(item.get("hostel")),
            "military_department": _as_bool(item.get("militaryDepartment")),
            "data_science": _as_bool(item.get("ds")),
            "top_data_science": _as_bool(item.get("topDs")),
            "internship": _as_bool(item.get("internship")),
            "scientific_laboratory": _as_bool(item.get("scientificLaboratory")),
            "special_scholarships": _as_bool(item.get("specialScholarships")),
            "partner_projects": _as_bool(item.get("partnerProjects")),
            "first_priority": (
                item.get("firstPriority")
                if isinstance(item.get("firstPriority"), (int, float))
                else None
            ),
        })
    return universities


def cached_entrance_subjects(
    db: Session,
    pairs: set[tuple[str, str]],
) -> dict[tuple[str, str], list[dict[str, Any]]]:
    """Return entrance subjects already cached for (okso code, level name) pairs."""
    if not pairs:
        return {}

    year = _resolve_year(db)
    key_to_pair: dict[str, tuple[str, str]] = {}
    for code, level in pairs:
        level_id = EGE_LEVEL_IDS.get(level)
        if level_id is None:
            continue
        key_to_pair[f"entrance:{year}:{code}:{level_id}"] = (code, level)
    if not key_to_pair:
        return {}

    try:
        rows = db.execute(
            text("select key, payload from ege_lookup_cache where key = any(:keys)"),
            {"keys": list(key_to_pair)},
        ).mappings().all()
    except SQLAlchemyError:
        db.rollback()
        logger.warning("Не удалось прочитать кэш ЕГЭ для карточки вуза.")
        return {}

    subjects: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        pair = key_to_pair.get(row["key"])
        payload = row["payload"]
        if pair is None or not isinstance(payload, list):
            continue
        subjects[pair] = [
            {"id": item["id"], "name": item["name"]}
            for item in payload
            if (
                isinstance(item, dict)
                and isinstance(item.get("id"), int)
                and isinstance(item.get("name"), str)
                and item["name"]
            )
        ]
    return subjects


def find_specialty(
    db: Session,
    year: int,
    okso_code: str,
    education_level: int,
    subjects: list[dict[str, Any]],
    points_type: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], bool, bool]:
    entrance_payload = {"oksoCode": okso_code, "educationLevelId": education_level}
    try:
        entrance, entrance_cached, entrance_stale = _get_or_fetch(
            db,
            f"entrance:{year}:{okso_code}:{education_level}",
            DETAIL_TTL,
            lambda: _normalize_entrance_subjects(
                _request_json(ENTRANCE_TEST_PATH.format(year=year), entrance_payload)
            ),
        )
    except EgeSourceError:
        logger.warning("Не удалось получить перечень ЕГЭ для %s", okso_code)
        entrance, entrance_cached, entrance_stale = [], False, False

    body = _selection_payload(subjects, points_type)
    body.update({
        "oksoCode": okso_code,
        "educationLevel": education_level,
        "cityNames": [],
        "withoutAEE": False,
        "withoutPortfolio": False,
        "withoutMedicalExamination": False,
        "onlyForSpo": False,
        "onlyForVo": False,
        "forForeigners": False,
        "onlyCitizensRf": False,
        "withoutPreviewTours": False,
    })
    url = (
        FIND_ORGANIZATIONS_PATH.format(year=year)
        + f"?page=0&size={PAGE_SIZE}&sort=minPassingScore,desc"
    )
    universities, organizations_cached, organizations_stale = _get_or_fetch(
        db,
        _cache_key("organizations", year, body),
        DETAIL_TTL,
        lambda: _normalize_universities(_request_json(url, body)),
    )
    if not isinstance(universities, list):
        raise EgeSourceError("Источник вернул некорректный список вузов.")
    return (
        entrance if isinstance(entrance, list) else [],
        universities,
        entrance_cached and organizations_cached,
        entrance_stale or organizations_stale,
    )


def _lock_for(key: str) -> threading.Lock:
    with _key_locks_lock:
        lock = _key_locks.get(key)
        if lock is None:
            lock = threading.Lock()
            _key_locks[key] = lock
        return lock


def _memory_get(key: str) -> Any | None:
    now = time.time()
    with _memory_lock:
        hit = _memory.get(key)
        if hit and hit[0] > now:
            return hit[1]
        if hit:
            _memory.pop(key, None)
    return None


def _memory_put(key: str, payload: Any) -> None:
    with _memory_lock:
        _memory[key] = (time.time() + MEMORY_TTL, payload)


def _is_fresh(expires_at: datetime) -> bool:
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return expires_at > datetime.now(timezone.utc)


def _read_cache(db: Session, key: str) -> EgeLookupCache | None:
    try:
        return db.get(EgeLookupCache, key)
    except SQLAlchemyError:
        db.rollback()
        logger.warning("Кэш подбора по ЕГЭ недоступен для чтения.")
        return None


def _write_cache(db: Session, key: str, payload: Any, ttl: int) -> None:
    now = datetime.now(timezone.utc)
    try:
        row = db.get(EgeLookupCache, key)
        if row is None:
            row = EgeLookupCache(key=key, payload=payload, fetched_at=now, expires_at=now + timedelta(seconds=ttl))
            db.add(row)
        else:
            row.payload = payload
            row.fetched_at = now
            row.expires_at = now + timedelta(seconds=ttl)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        logger.warning("Не удалось сохранить кэш подбора по ЕГЭ.")


def _get_or_fetch(
    db: Session,
    key: str,
    ttl: int,
    fetch: Callable[[], Any],
) -> tuple[Any, bool, bool]:
    cached = _memory_get(key)
    if cached is not None:
        return cached, True, False

    row = _read_cache(db, key)
    if row is not None and _is_fresh(row.expires_at):
        _memory_put(key, row.payload)
        return row.payload, True, False

    with _lock_for(key):
        cached = _memory_get(key)
        if cached is not None:
            return cached, True, False

        row = _read_cache(db, key)
        if row is not None and _is_fresh(row.expires_at):
            _memory_put(key, row.payload)
            return row.payload, True, False

        try:
            payload = fetch()
        except EgeSourceError:
            if row is not None:
                _memory_put(key, row.payload)
                return row.payload, True, True
            raise

        _write_cache(db, key, payload, ttl)
        _memory_put(key, payload)
        return payload, False, False
