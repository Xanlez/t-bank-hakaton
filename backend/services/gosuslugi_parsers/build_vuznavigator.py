#!/usr/bin/env python3
"""Выгрузка вузов и их образовательных программ с Госуслуг (vuznavigator).

Данные берутся из открытых JSON-эндпоинтов, которые использует браузер:
  список        POST /api/vuz-navigator/public/v1/<ГОД>/find-organizations?page=&size=
  карточка      GET  /api/vuz-navigator/public/v1/<ГОД>/organization/<id>
  программы     POST /api/vuz-navigator/public/v1/<ГОД>/educational-programs/items?page=&size=
                тело: {"educationLevelsIds": [], "oksoCodes": [], "educationFormsIds": [],
                       "subjectsEgeIds": [], "orgId": <id>}
  календарь     POST /api/vuz-navigator/public/v1/<ГОД>/admission_events?page=&size=
                тело: {"orgId": <id>}
  ссылки        GET  /api/vuz-navigator/public/v1/<ГОД>/organization-useful-links/<id>

``educational-programs/items`` отдаёт по каждому предложению вуза специальность ОКСО,
направления подготовки, конкретные программы, форму обучения, тип мест, количество
мест и стоимость обучения за год — это и есть «специальности и цены» витрины.

Запись идёт через SQLAlchemy в схему ``vuznavigator`` той же базы, что и
остальные сервисы: подключение берётся из ``PARSER_DATABASE_URL`` или
``DATABASE_URL`` (см. backend/db/session.py). Повторный запуск обновляет
существующие записи по естественным ключам и не создаёт дублей.

Схема (3НФ, справочники + связи M:N):
  meta                          — параметры выгрузки
  countries                     — страны
  regions                       — регионы, FK -> countries
  cities                        — города, UNIQUE(name, region_id), FK -> regions
  websites                      — сайты, UNIQUE(url)
  education_levels              — справочник уровней образования
  organizations                 — вузы/филиалы, FK -> cities, websites, self
  organization_education_levels — M:N организация <-> уровень образования
  specialties                   — укрупнённые специальности ОКСО, UNIQUE(code)
  directions                    — направления подготовки, FK -> specialties
  education_forms               — формы обучения (очная, заочная, очно-заочная)
  place_types                   — типы мест (КЦП, квоты, платные)
  program_variants              — конкретные образовательные программы
  programs                      — предложения вуза: специальность + форма + места + цена
  program_directions            — M:N программа <-> направление подготовки
  program_variants_link         — M:N программа <-> вариант программы
  admission_events              — этапы приёмной кампании вуза
  organization_links            — полезные ссылки карточки вуза

Запуск из корня проекта:
    python -m backend.services.gosuslugi_parsers.build_vuznavigator
    python -m backend.services.gosuslugi_parsers.build_vuznavigator --year 2026 --workers 12
    python -m backend.services.gosuslugi_parsers.build_vuznavigator --no-programs --no-events
    python -m backend.services.gosuslugi_parsers.build_vuznavigator --json ""  # без JSON-выгрузки
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryFile
from typing import TypeVar

from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from ...config import IMPORT_NOT_PUBLISHED_EXIT_CODE
from ...db.crud.bulk import chunked
from ...db.session import create_database_engine
from .config import (
    ADMISSION_EVENT_PAGE_SIZE, ADMISSION_EVENTS_PATH, API_HOST, CARD_PATH, CARD_URL, DB_SCHEMA,
    DEFAULT_JSON, FILTERS, HEADERS, LIST_PATH, PROGRAM_FILTER, PROGRAM_PAGE_SIZE, PROGRAMS_PATH,
    USEFUL_LINKS_PATH,
)
from .crud.vuz_catalog import CatalogNotPublished, publish_catalog
from .db_utils import database_error_message, resolve_database_url
from .normalize_vuz import clean_city, clean_email, clean_int, clean_text, clean_url, to_money
from .schemas import prepare_vuz_schema

# --------------------------------------------------------------------------- API


def _get_json(url: str, data: bytes | None = None, retries: int = 4) -> object:
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, data=data, headers=HEADERS, method="POST" if data else "GET")
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise
            if e.code in (429, 500, 502, 503, 504):
                last_error = RuntimeError(f"HTTP {e.code}")
            else:
                raise RuntimeError(f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:200]}") from e
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            last_error = e
        time.sleep(2 ** attempt)
    raise RuntimeError(f"Не удалось получить {url}: {last_error}")


class IncompleteDownload(RuntimeError):
    """The source returned only part of the requested data."""


def fetch_list(year: int, size: int) -> list[dict]:
    by_id: dict[int, dict] = {}
    page = 0
    while True:
        url = API_HOST + LIST_PATH.format(year=year) + f"?page={page}&size={size}"
        payload = _get_json(url, json.dumps(FILTERS, ensure_ascii=False).encode("utf-8"))
        batch = payload.get("content") if isinstance(payload, dict) else None
        if not isinstance(batch, list):
            raise IncompleteDownload("Источник вернул некорректный список вузов.")
        if not batch:
            break
        before = len(by_id)
        for item in batch:
            org_id = clean_int(item.get("organizationId")) if isinstance(item, dict) else None
            if org_id is None:
                raise IncompleteDownload("В списке вузов найдена запись без идентификатора.")
            by_id[org_id] = dict(item, organizationId=org_id)
        if len(by_id) == before:
            raise IncompleteDownload("Источник повторил страницу списка вузов.")
        print(f"  список, страница {page}: +{len(batch)} (всего {len(by_id)})")
        if len(batch) < size:
            break
        page += 1
    return list(by_id.values())


def fetch_card(year: int, org_id: int) -> dict | None:
    try:
        payload = _get_json(API_HOST + CARD_PATH.format(year=year, org_id=org_id), retries=3)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise
    if not isinstance(payload, dict):
        raise RuntimeError("Источник вернул некорректную карточку вуза.")
    return payload


def fetch_cards(year: int, ids: list[int], workers: int) -> dict[int, dict]:
    return _fetch_parallel(ids, lambda org_id: fetch_card(year, org_id), workers, "карточки")


Fetched = TypeVar("Fetched", dict, list)


def _fetch_parallel(ids: list[int], fetch: Callable[[int], Fetched | None], workers: int,
                    label: str) -> dict[int, Fetched]:
    results: dict[int, Fetched] = {}
    empty = partial = failed = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fetch, item): item for item in ids}
        for done, future in enumerate(as_completed(futures), start=1):
            try:
                value = future.result()
            except IncompleteDownload:
                partial += 1
            except (RuntimeError, urllib.error.URLError, TimeoutError):
                failed += 1
            else:
                if value:
                    results[futures[future]] = value
                else:
                    empty += 1
            if done % 200 == 0 or done == len(ids):
                print(
                    f"  {label}: {done}/{len(ids)} (получено {len(results)}, пусто {empty}, "
                    f"частично {partial}, ошибок {failed})", flush=True,
                )
    if partial or failed:
        raise IncompleteDownload(f"Не удалось полностью загрузить раздел «{label}».")
    return results


def _fetch_pages(path: str, payload: dict, size: int) -> list[dict]:
    rows: dict[int, dict] = {}
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    page = 0
    while True:
        try:
            batch = _get_json(f"{API_HOST}{path}?page={page}&size={size}", data, retries=3)
            if not isinstance(batch, list):
                raise RuntimeError("Источник вернул некорректную страницу.")
            before = len(rows)
            for item in batch:
                record_id = clean_int(item.get("id")) if isinstance(item, dict) else None
                if record_id is None:
                    raise RuntimeError("Получена запись без идентификатора.")
                rows[record_id] = dict(item, id=record_id)
            if batch and len(rows) == before:
                raise RuntimeError("Источник повторил страницу.")
        except (RuntimeError, urllib.error.URLError, TimeoutError) as error:
            if isinstance(error, urllib.error.HTTPError) and error.code == 404 and page == 0:
                return []
            if rows:
                raise IncompleteDownload("Получена только часть страниц.") from error
            raise
        if len(batch) < size:
            return list(rows.values())
        page += 1


def fetch_programs(year: int, org_id: int, size: int) -> list[dict]:
    return _fetch_pages(PROGRAMS_PATH.format(year=year), dict(PROGRAM_FILTER, orgId=org_id), size)


def fetch_admission_events(year: int, org_id: int, size: int) -> list[dict]:
    events = _fetch_pages(ADMISSION_EVENTS_PATH.format(year=year), {"orgId": org_id}, size)
    return [dict(event, __org_id=org_id) for event in events]


def fetch_useful_links(year: int, org_id: int) -> dict | None:
    try:
        payload = _get_json(API_HOST + USEFUL_LINKS_PATH.format(year=year, org_id=org_id), retries=3)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise
    if not isinstance(payload, dict):
        raise RuntimeError("Источник вернул некорректные ссылки вуза.")
    return payload


def fetch_programs_many(year: int, ids: list[int], workers: int, size: int) -> dict[int, list[dict]]:
    return _fetch_parallel(
        ids, lambda org_id: fetch_programs(year, org_id, size), workers, "программы"
    )


def fetch_events_many(year: int, ids: list[int], workers: int, size: int) -> dict[int, list[dict]]:
    return _fetch_parallel(
        ids, lambda org_id: fetch_admission_events(year, org_id, size), workers, "календарь приёма"
    )


def fetch_links_many(year: int, ids: list[int], workers: int) -> dict[int, dict]:
    return _fetch_parallel(
        ids, lambda org_id: fetch_useful_links(year, org_id), workers, "полезные ссылки"
    )


def build_database(
    engine: Engine,
    items: list[dict],
    cards: dict[int, dict],
    meta: dict,
    *,
    year: int,
    workers: int,
    program_page_size: int,
    event_page_size: int,
    with_programs: bool,
    with_events: bool,
    with_links: bool,
    org_chunk: int = 40,
    program_export: list[dict] | None = None,
    full_snapshot: bool = False,
) -> dict:
    if full_snapshot and not (with_programs and with_events and with_links):
        raise ValueError("Для публикации кампании нужны программы, календарь и ссылки.")
    org_ids = [item["organizationId"] for item in items]
    with TemporaryFile(mode="w+t", encoding="utf-8") as snapshot:
        completed = 0
        for chunk in chunked(org_ids, org_chunk):
            programs = fetch_programs_many(year, chunk, workers, program_page_size) if with_programs else {}
            events = fetch_events_many(year, chunk, workers, event_page_size) if with_events else {}
            links = fetch_links_many(year, chunk, workers) if with_links else {}
            programs_raw = [row for rows in programs.values() for row in rows]
            if program_export is not None:
                program_export.extend(compact_program(program) for program in programs_raw)
            json.dump({
                "programs": programs_raw,
                "events": [row for rows in events.values() for row in rows],
                "links": [[org_id, links.get(org_id, {})] for org_id in chunk] if with_links else [],
                "orgs_with_programs": len(programs),
            }, snapshot, ensure_ascii=False)
            snapshot.write("\n")
            completed += len(chunk)
            print(f"Обработано вузов: {completed}/{len(org_ids)}", flush=True)

        snapshot.seek(0)
        print("Публикую каталог в PostgreSQL.", flush=True)
        prepare_vuz_schema(engine)
        try:
            return publish_catalog(
                engine, items, cards, dict(meta, year=year),
                (json.loads(line) for line in snapshot), full_snapshot=full_snapshot,
            )
        except CatalogNotPublished as error:
            raise IncompleteDownload(str(error)) from error


def export_json(path: Path, items: list[dict], cards: dict[int, dict], meta: dict) -> None:
    records = []
    for item in items:
        card = cards.get(item["organizationId"]) or {}
        records.append({
            "id": item["organizationId"],
            "name": clean_text(item.get("humanReadableTitle"))
            or clean_text(item.get("shortTitle"))
            or f"Организация {item['organizationId']}",
            "short_title": clean_text(item.get("shortTitle")),
            "full_title": clean_text(item.get("fullTitle")),
            "site": clean_url(card.get("site")),
            "email": clean_email(card.get("email")),
            "phone": clean_text(card.get("phone")),
            "address": clean_text(card.get("address")),
            "city": clean_city(card.get("city") or item.get("city")),
            "region": clean_text(item.get("regionName") or card.get("regionName")),
            "country": clean_text(item.get("countryName") or card.get("countryName")),
            "is_branch": item.get("filial"),
            "is_state": item.get("state"),
            "has_hostel": item.get("hostel"),
            "hostel_capacity": card.get("hostelCapacity"),
            "education_levels": card.get("educationLevelsList"),
            "card_url": CARD_URL.format(org_id=item["organizationId"]),
        })
    records.sort(key=lambda record: ((record["name"] or "").lower(), record["id"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "universities": records}, f, ensure_ascii=False, indent=2)


def compact_program(program: dict) -> dict:
    """Компактная запись программы для JSON-выгрузки."""
    cost = to_money(program.get("costOfStudy"))
    cost_foreigner = to_money(program.get("costOfStudyForeigner"))
    return {
        "id": program.get("id"),
        "organization_id": program.get("organizationId"),
        "organization": clean_text(program.get("humanReadableTitle")),
        "region": clean_text(program.get("regionName")),
        "city": clean_city(program.get("city")),
        "specialty_code": clean_text(program.get("oksoCode")),
        "specialty": clean_text(program.get("oksoName")),
        "level": clean_text(program.get("educationLevelName")),
        "education_form": clean_text(program.get("educationFormName")),
        "place_type": clean_text(program.get("placeTypeName")),
        "number_places": clean_int(program.get("numberPlaces")),
        "cost_of_study": float(cost) if cost is not None else None,
        "cost_of_study_foreigner": float(cost_foreigner) if cost_foreigner is not None else None,
        "directions": [
            f"{clean_text(d.get('code')) or ''} {clean_text(d.get('name')) or ''}".strip()
            for d in program.get("directions") or []
        ],
        "programs": [
            {
                "id": variant.get("id"),
                "name": clean_text(variant.get("name")),
                "study_duration": clean_int(variant.get("studyDuration")),
            }
            for variant in program.get("programs") or []
        ],
    }


def export_programs_json(path: Path, records: list[dict]) -> None:
    """Плоская выгрузка специальностей и цен по вузам."""
    records.sort(key=lambda record: (
        record["organization_id"] or 0,
        record["specialty_code"] or "",
        record["id"] or 0,
    ))
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Вузы, специальности и цены Госуслуг -> PostgreSQL (схема vuznavigator)."
    )
    parser.add_argument("--year", type=int, default=date.today().year, help="год приёмной кампании (по умолчанию текущий)")
    parser.add_argument("--size", type=int, default=500, help="размер страницы списка")
    parser.add_argument("--workers", type=int, default=10, help="потоков для карточек и программ")
    parser.add_argument(
        "--program-page-size",
        type=int,
        default=PROGRAM_PAGE_SIZE,
        help="размер страницы образовательных программ",
    )
    parser.add_argument(
        "--event-page-size",
        type=int,
        default=ADMISSION_EVENT_PAGE_SIZE,
        help="размер страницы календаря приёма",
    )
    parser.add_argument("--no-programs", action="store_true", help="не загружать специальности и цены")
    parser.add_argument("--no-events", action="store_true", help="не загружать календарь приёма")
    parser.add_argument("--no-links", action="store_true", help="не загружать полезные ссылки карточки")
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="обработать только первые N вузов из списка (0 — все)",
    )
    parser.add_argument(
        "--database-url",
        default=os.getenv("PARSER_DATABASE_URL") or None,
        help="строка подключения; по умолчанию DATABASE_URL из окружения",
    )
    parser.add_argument(
        "--json",
        default=str(DEFAULT_JSON),
        help="файл плоского JSON ('' — не писать)",
    )
    parser.add_argument(
        "--json-programs",
        default="",
        help="файл JSON с программами и ценами ('' — не писать)",
    )
    parser.add_argument("--no-json", action="store_true", help="не писать JSON-выгрузку")
    args = parser.parse_args()
    if args.no_json:
        args.json = ""

    database_url = resolve_database_url(args.database_url)
    try:
        engine = create_database_engine(database_url)
    except ModuleNotFoundError as error:
        raise SystemExit(f"Не установлен драйвер БД: {error.name}.") from error

    print(f"Запрашиваю список вузов за {args.year} год...")
    try:
        items = fetch_list(args.year, args.size)
    except IncompleteDownload as error:
        print(str(error), file=sys.stderr)
        return IMPORT_NOT_PUBLISHED_EXIT_CODE
    except RuntimeError as error:
        raise SystemExit(str(error)) from error
    if not items:
        print("Список пуст.", file=sys.stderr)
        return IMPORT_NOT_PUBLISHED_EXIT_CODE
    if args.limit:
        items = sorted(items, key=lambda item: item["organizationId"])[: args.limit]
    print(f"Вузов в списке: {len(items)}")

    print(f"Запрашиваю карточки ({args.workers} потоков)...")
    try:
        cards = fetch_cards(args.year, [item["organizationId"] for item in items], args.workers)
    except IncompleteDownload as error:
        print(str(error), file=sys.stderr)
        return IMPORT_NOT_PUBLISHED_EXIT_CODE

    meta = {
        "source": "https://www.gosuslugi.ru/vuznavigator/universities",
        "api_list": API_HOST + LIST_PATH.format(year=args.year),
        "api_card": API_HOST + CARD_PATH.format(year=args.year, org_id="<id>"),
        "api_programs": API_HOST + PROGRAMS_PATH.format(year=args.year),
        "api_admission_events": API_HOST + ADMISSION_EVENTS_PATH.format(year=args.year),
        "api_useful_links": API_HOST + USEFUL_LINKS_PATH.format(year=args.year, org_id="<id>"),
        "year": args.year,
        "parsed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "organizations": len(items),
        "with_card": len(cards),
        "with_programs": not args.no_programs,
        "with_events": not args.no_events,
        "with_links": not args.no_links,
        "prices": "costOfStudy и costOfStudyForeigner — стоимость обучения за год, рубли",
    }

    program_records: list[dict] | None = [] if args.json_programs else None

    try:
        stats = build_database(
            engine,
            items,
            cards,
            meta,
            year=args.year,
            workers=args.workers,
            program_page_size=args.program_page_size,
            event_page_size=args.event_page_size,
            with_programs=not args.no_programs,
            with_events=not args.no_events,
            with_links=not args.no_links,
            program_export=program_records,
            full_snapshot=not (args.limit or args.no_programs or args.no_events or args.no_links),
        )
    except IncompleteDownload as error:
        print(str(error), file=sys.stderr)
        return IMPORT_NOT_PUBLISHED_EXIT_CODE
    except OperationalError as error:
        raise SystemExit(
            f"Не удалось подключиться к PostgreSQL: {database_error_message(error)}"
        ) from error
    except SQLAlchemyError as error:
        raise SystemExit(f"Ошибка записи в PostgreSQL: {database_error_message(error)}") from error
    finally:
        engine.dispose()

    if args.json:
        export_json(Path(args.json), items, cards, meta)
    if args.json_programs and program_records is not None:
        export_programs_json(Path(args.json_programs), program_records)
        print(f"  записано программ в JSON: {len(program_records)}")

    print(f"\nГотово: {DB_SCHEMA} в PostgreSQL")
    print(f"  записано организаций за прогон: {stats.pop('_upserted')}")
    print(f"  связей вуз-уровень за прогон: {stats.pop('_links')}")
    counters = stats.pop("_counters")
    print(f"  записано программ за прогон: {counters['programs']}")
    print(f"  связей программы за прогон: {counters['program_links']}")
    print(f"  вариантов программ за прогон: {counters['variants']}")
    print(f"  этапов приёма за прогон: {counters['events']}")
    print(f"  полезных ссылок за прогон: {counters['useful_links']}")
    print(f"  вузов с программами за прогон: {counters['orgs_with_programs']}")
    if counters["programs_skipped"]:
        print(f"  пропущено программ без организации: {counters['programs_skipped']}")
    for key, value in stats.items():
        print(f"  {key}: {value}")
    if args.json:
        print(f"  {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
