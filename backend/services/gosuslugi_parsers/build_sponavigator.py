#!/usr/bin/env python3
"""Навигатор СПО Госуслуг -> PostgreSQL проекта (схема ``sponavigator``).

Открытые эндпоинты (без авторизации и cookies):

  организации:
    POST /api/spo-navigator/public/v1/spoOrganizations?page=0&size=2000
    тело: {"fields": [...]}                     -> массив организаций

  специальности с местами (в одной записи и вуз, и программа):
    POST /api/spo-navigator/public/v2/spoSpecialties?page=0&size=1000&sort=specialtyName,asc
    тело: {"formPaymentCodeList":[],"formEducationCodeList":[],
           "educationLevelCodeList":[],"levelIdList":[],"oksoIdList":[],
           "okpoList":[],"fields":[...]}
    -> {"content": [...], "hasNext": true}

Коды справочников сверены с подписями в карточках на портале:
  formEducationCode  1 очная, 2 заочная, 3 очно-заочная
  formPaymentCode    1 бюджет, 2 платно
  educationLevelCode 1 после 9 класса, 2 после 11 класса (база приёма)
  levelId            1 профессия (ППКРС), 2 специальность (ППССЗ)
  levelBudgetCode    0 платно, 1 федеральный бюджет, 2 бюджет субъекта РФ,
                     3 местный бюджет

Запись идёт через SQLAlchemy в схему ``sponavigator`` той же базы, что и
остальные сервисы: подключение берётся из ``PARSER_DATABASE_URL`` или
``DATABASE_URL``. Повторный запуск обновляет записи по естественным ключам.

Запуск из корня проекта:
    python -m backend.services.gosuslugi_parsers.build_sponavigator
    python -m backend.services.gosuslugi_parsers.build_sponavigator --page-size 1000
"""

from __future__ import annotations

import argparse
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime

from sqlalchemy.exc import OperationalError, SQLAlchemyError

from ...db.session import create_database_engine
from .config import API_HOST, SPO_DB_SCHEMA, SPO_HEADERS, SPO_ORG_FIELDS, SPO_ORGS_PATH, SPO_SPEC_FIELDS, SPO_SPECS_PATH
from .crud.spo_catalog import persist_catalog
from .db_utils import database_error_message, resolve_database_url
from .schemas import prepare_spo_schema

# --------------------------------------------------------------------- запросы


def _post(url: str, payload: dict, retries: int = 4) -> object:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(
                url, data=data, headers=SPO_HEADERS, method="POST"
            )
            with urllib.request.urlopen(req, timeout=90) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:200]
            if e.code in (429, 500, 502, 503, 504):
                last_error = RuntimeError(f"HTTP {e.code}")
            else:
                raise RuntimeError(f"HTTP {e.code}: {body}") from e
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            last_error = e
        time.sleep(2**attempt)
    raise RuntimeError(f"Не удалось получить {url}: {last_error}")


def fetch_organizations(page_size: int) -> list[dict]:
    items: dict[str, dict] = {}
    page = 0
    while True:
        url = (
            f"{API_HOST}{SPO_ORGS_PATH}?page={page}&size={page_size}&sort=fullTitle,asc"
        )
        batch = _post(url, {"fields": SPO_ORG_FIELDS})
        if not isinstance(batch, list) or not batch:
            break
        for item in batch:
            okpo = str(item.get("okpo") or "").strip()
            if not okpo:
                continue
            items[okpo] = item
        print(f"  организации, страница {page}: +{len(batch)} (всего {len(items)})")
        if len(batch) < page_size:
            break
        page += 1
    return list(items.values())


def fetch_specialties(page_size: int) -> list[dict]:
    items: dict[str, dict] = {}
    payload = {
        "formPaymentCodeList": [],
        "formEducationCodeList": [],
        "educationLevelCodeList": [],
        "levelIdList": [],
        "oksoIdList": [],
        "okpoList": [],
        "fields": SPO_SPEC_FIELDS,
    }
    page = 0
    while True:
        url = f"{API_HOST}{SPO_SPECS_PATH}?page={page}&size={page_size}&sort=specialtyName,asc"
        response = _post(url, payload)
        content = response.get("content") if isinstance(response, dict) else []
        content = content or []
        has_next = bool(response.get("hasNext")) if isinstance(response, dict) else False
        for item in content:
            spec_id = item.get("id")
            if spec_id is None:
                continue
            items[str(spec_id)] = item
        print(f"  специальности, страница {page}: +{len(content)} (всего {len(items)})")
        if not content or not has_next:
            break
        page += 1
    return list(items.values())


def build_database(engine, orgs: list[dict], specs: list[dict], meta: dict) -> dict:
    prepare_spo_schema(engine)

    return persist_catalog(engine, orgs, specs, meta)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Навигатор СПО -> PostgreSQL (схема sponavigator)."
    )
    parser.add_argument(
        "--page-size", type=int, default=1000, help="размер страницы специальностей"
    )
    parser.add_argument(
        "--org-page-size", type=int, default=2000, help="размер страницы организаций"
    )
    parser.add_argument(
        "--database-url",
        default=os.getenv("PARSER_DATABASE_URL") or None,
        help="строка подключения; по умолчанию DATABASE_URL из окружения",
    )
    args = parser.parse_args()

    database_url = resolve_database_url(args.database_url)
    try:
        engine = create_database_engine(database_url)
    except ModuleNotFoundError as error:
        raise SystemExit(f"Не установлен драйвер БД: {error.name}.") from error

    print("Запрашиваю организации СПО...")
    try:
        orgs = fetch_organizations(args.org_page_size)
        print(f"Организаций: {len(orgs)}")

        print("Запрашиваю специальности с количеством мест...")
        specs = fetch_specialties(args.page_size)
    except RuntimeError as error:
        raise SystemExit(str(error)) from error
    print(f"Записей программ: {len(specs)}")

    meta = {
        "source": "https://www.gosuslugi.ru/sponavigator/organizations",
        "api_organizations": API_HOST + SPO_ORGS_PATH,
        "api_specialties": API_HOST + SPO_SPECS_PATH,
        "parsed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "organizations": len(orgs),
        "programs_raw": len(specs),
        "code_meanings": "сверены с подписями карточек на портале (очная/заочная/очно-заочная, после 9/11 класса)",
    }

    try:
        stats = build_database(engine, orgs, specs, meta)
    except OperationalError as error:
        raise SystemExit(
            f"Не удалось подключиться к PostgreSQL: {database_error_message(error)}"
        ) from error
    except SQLAlchemyError as error:
        raise SystemExit(f"Ошибка записи в PostgreSQL: {database_error_message(error)}") from error
    finally:
        engine.dispose()

    print(f"\nГотово: {SPO_DB_SCHEMA} в PostgreSQL")
    print(f"  организаций записано за прогон: {stats.pop('_organizations_upserted')}")
    print(f"  связей за прогон: {stats.pop('_links')}")
    print(f"  пропущено записей: {stats.pop('_skipped')}")
    for key, value in stats.items():
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
