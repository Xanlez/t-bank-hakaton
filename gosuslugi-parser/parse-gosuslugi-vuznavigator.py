#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Парсер списка вузов с Госуслуг (vuznavigator), включая сайт каждого вуза.

Страница https://www.gosuslugi.ru/vuznavigator/universities — Angular-приложение,
поэтому HTML парсить бессмысленно. Данные отдают открытые JSON-эндпоинты
(без авторизации и cookies):

  1) Список:
     POST /api/vuz-navigator/public/v1/<ГОД>/find-organizations?page=0&size=500
     тело: пустые фильтры

  2) Карточка вуза (там site, адрес, телефон, email):
     GET  /api/vuz-navigator/public/v1/<ГОД>/organization/<organizationId>

Карточки тянутся параллельно (по умолчанию 10 потоков).

Запуск:
    python parse-gosuslugi-vuznavigator.py
    python parse-gosuslugi-vuznavigator.py --year 2026 --workers 12
    python parse-gosuslugi-vuznavigator.py --no-details        # только список, без сайтов

Результат: universities.json (все поля + site/адрес/телефон/email) и universities.txt.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

API_HOST = "https://www.gosuslugi.ru"
LIST_PATH = "/api/vuz-navigator/public/v1/{year}/find-organizations"
CARD_PATH = "/api/vuz-navigator/public/v1/{year}/organization/{org_id}"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json",
    "Referer": "https://www.gosuslugi.ru/vuznavigator/universities",
    "Accept-Language": "ru",
}

# Пустые фильтры = без ограничений, то есть весь справочник.
FILTERS = {
    "educationLevels": [],
    "cityNames": [],
    "oksoCodes": [],
    "withoutAEE": False,
    "withoutPortfolio": False,
    "withoutMedicalExamination": False,
    "onlyForSpo": False,
    "onlyForVo": False,
    "forForeigners": False,
    "onlyCitizensRf": False,
    "withoutPreviewTours": False,
}


def _get_json(url: str, data: bytes | None = None, retries: int = 4) -> dict:
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(
                url, data=data, headers=HEADERS, method="POST" if data else "GET"
            )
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


def fetch_list(year: int, size: int) -> list[dict]:
    by_id: dict[int, dict] = {}
    page = 0
    while True:
        url = API_HOST + LIST_PATH.format(year=year) + f"?page={page}&size={size}"
        batch = _get_json(url, json.dumps(FILTERS, ensure_ascii=False).encode("utf-8")).get("content") or []
        if not batch:
            break
        for item in batch:
            by_id[item.get("organizationId")] = item
        print(f"  список, страница {page}: +{len(batch)} (всего {len(by_id)})")
        if len(batch) < size:
            break
        page += 1
    return list(by_id.values())


def fetch_card(year: int, org_id: int) -> dict | None:
    url = API_HOST + CARD_PATH.format(year=year, org_id=org_id)
    try:
        return _get_json(url, retries=3)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    except RuntimeError:
        return None


def fetch_cards(year: int, ids: list[int], workers: int) -> dict[int, dict]:
    cards: dict[int, dict] = {}
    failed: list[int] = []
    done = 0
    lock = threading.Lock()
    total = len(ids)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(fetch_card, year, i): i for i in ids}
        for fut in as_completed(futures):
            org_id = futures[fut]
            try:
                card = fut.result()
            except Exception:
                card = None
            with lock:
                done += 1
                if card:
                    cards[org_id] = card
                else:
                    failed.append(org_id)
                if done % 100 == 0 or done == total:
                    print(f"  карточки: {done}/{total} (получено {len(cards)}, без данных {len(failed)})")

    if failed:
        print(f"  без карточки: {len(failed)} (нет на сервере или запрос не удался)")
    return cards


def normalize_site(value: str | None) -> str | None:
    """В справочнике часть сайтов записана без схемы — приводим к http(s)."""
    if not value:
        return None
    value = value.strip()
    if not value:
        return None
    if value.startswith(("http://", "https://")):
        return value
    if value.startswith("//"):
        return "https:" + value
    return "https://" + value.lstrip("/")


def normalize(item: dict, card: dict | None) -> dict:
    card = card or {}
    return {
        "id": item.get("organizationId"),
        "name": item.get("humanReadableTitle") or item.get("shortTitle"),
        "short_title": item.get("shortTitle"),
        "full_title": item.get("fullTitle"),
        "site": normalize_site(card.get("site")),
        "email": card.get("email") or None,
        "phone": card.get("phone") or None,
        "address": card.get("address") or None,
        "city": item.get("city") or card.get("city"),
        "region": item.get("regionName") or card.get("regionName"),
        "region_id": item.get("regionId"),
        "country": item.get("countryName"),
        "is_branch": item.get("filial"),
        "is_state": item.get("state"),
        "has_hostel": item.get("hostel"),
        "hostel_capacity": card.get("hostelCapacity"),
        "has_military_department": item.get("militaryDepartment"),
        "has_internship": item.get("internship"),
        "has_scientific_laboratory": item.get("scientificLaboratory"),
        "has_special_scholarships": item.get("specialScholarships"),
        "has_partner_projects": item.get("partnerProjects"),
        "has_necessary_equipment": item.get("haveNecessaryEquipment"),
        "has_practice_employers": item.get("havePracticEmpliyers"),
        "has_additional_qualifications": item.get("haveAdditionalQualifications"),
        "has_financial_social_support": item.get("haveFinancialSocialSupport"),
        "has_club_association": item.get("haveClubAssociation"),
        "education_levels": card.get("educationLevelsList"),
        "card_url": f"https://www.gosuslugi.ru/vuznavigator/universities/{item.get('organizationId')}",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Выгрузка вузов с Госуслуг вместе с сайтами")
    parser.add_argument("--year", type=int, default=2026, help="год приёмной кампании (по умолчанию 2026)")
    parser.add_argument("--size", type=int, default=500, help="размер страницы API списка (по умолчанию 500)")
    parser.add_argument("--workers", type=int, default=10, help="потоков для карточек (по умолчанию 10)")
    parser.add_argument("--out", default="universities", help="базовое имя выходных файлов")
    parser.add_argument("--no-details", action="store_true", help="не запрашивать карточки (без сайтов)")
    args = parser.parse_args()

    print(f"Запрашиваю список вузов за {args.year} год...")
    items = fetch_list(args.year, args.size)
    if not items:
        print("Ничего не получено.", file=sys.stderr)
        return 1
    print(f"Вузов в списке: {len(items)}")

    cards: dict[int, dict] = {}
    if not args.no_details:
        print(f"Запрашиваю карточки ({args.workers} потоков)...")
        cards = fetch_cards(args.year, [i["organizationId"] for i in items], args.workers)

    records = [normalize(i, cards.get(i["organizationId"])) for i in items]
    records.sort(key=lambda r: ((r["name"] or "").lower(), r["id"] or 0))

    meta = {
        "source": "https://www.gosuslugi.ru/vuznavigator/universities",
        "api_list": API_HOST + LIST_PATH.format(year=args.year),
        "api_card": API_HOST + CARD_PATH.format(year=args.year, org_id="<id>"),
        "year": args.year,
        "parsed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "count": len(records),
        "with_site": sum(1 for r in records if r["site"]),
    }

    json_path = f"{args.out}.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump({"meta": meta, "universities": records}, f, ensure_ascii=False, indent=2)

    txt_path = f"{args.out}.txt"
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(f"# Вузы и филиалы — {args.year}, источник: {meta['source']}\n")
        f.write(f"# Выгружено: {meta['parsed_at']}, записей: {len(records)}, с сайтом: {meta['with_site']}\n\n")
        for n, r in enumerate(records, 1):
            kind = "филиал" if r["is_branch"] else "вуз"
            place = ", ".join(x for x in (r["city"], r["region"]) if x)
            f.write(f"{n}. {r['name']} ({kind})\n")
            f.write(f"   {r['full_title']}\n")
            if place:
                f.write(f"   {place}\n")
            f.write(f"   Сайт: {r['site'] or '—'}\n")
            contacts = [x for x in (r["phone"], r["email"]) if x]
            if contacts:
                f.write(f"   {' · '.join(contacts)}\n")
            f.write("\n")

    sites_path = f"{args.out}-sites.txt"
    with open(sites_path, "w", encoding="utf-8") as f:
        for r in records:
            f.write(f"{r['name']}\t{r['site'] or ''}\n")

    print(f"\nГотово: {len(records)} записей, с сайтом {meta['with_site']}")
    print(f"  {json_path}")
    print(f"  {txt_path}")
    print(f"  {sites_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
