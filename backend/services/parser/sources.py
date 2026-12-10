#!/usr/bin/env python3
"""CLI for managing crawlable university websites in PostgreSQL (admissions.crawl_sources)."""

import argparse
import json
from pathlib import Path

from . import db as pg_db


def cmd_list(enabled_only: bool = False) -> None:
    with pg_db.get_conn() as conn:
        rows = pg_db.list_crawl_sources(conn, enabled_only=enabled_only)
    if not rows:
        print("Список источников пуст.")
        return
    for r in rows:
        state = "ON " if r["enabled"] else "OFF"
        print(
            f"[{state}] {r['slug']:12s} | {r['name']} | {r['start_url']} "
            f"(depth={r['max_depth']}, pages={r['max_pages']}, last={r.get('last_status') or '—'})"
        )


def cmd_add(
    slug: str,
    name: str,
    url: str,
    city: str | None = None,
    domains: list[str] | None = None,
    max_depth: int = 3,
    max_pages: int = 30,
    disabled: bool = False,
) -> None:
    with pg_db.get_conn() as conn:
        row = pg_db.upsert_crawl_source(
            conn,
            slug=slug.strip().lower(),
            name=name.strip(),
            start_url=url.strip(),
            city=city.strip() if city else None,
            allowed_domains=domains or [],
            max_depth=max_depth,
            max_pages=max_pages,
            enabled=not disabled,
        )
    print(f"Сохранено: {row['slug']} -> {row['start_url']} (enabled={row['enabled']})")


def cmd_import_json(path: str) -> None:
    items = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(items, list):
        raise ValueError("JSON должен содержать список объектов.")
    with pg_db.get_conn() as conn:
        for item in items:
            pg_db.upsert_crawl_source(
                conn,
                slug=item["slug"].strip().lower(),
                name=item["name"].strip(),
                start_url=item["start_url"].strip(),
                city=item.get("city"),
                allowed_domains=item.get("allowed_domains") or [],
                max_depth=int(item.get("max_depth", 3)),
                max_pages=int(item.get("max_pages", 30)),
                enabled=bool(item.get("enabled", True)),
            )
    print(f"Импортировано источников: {len(items)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Управление списком сайтов вузов для краулера (admissions.crawl_sources).")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="Показать все источники")
    p_list.add_argument("--enabled-only", action="store_true", help="Только включённые")

    p_add = sub.add_parser("add", help="Добавить или обновить сайт вуза")
    p_add.add_argument("--slug", required=True, help="Короткий код вуза (например: hse, itmo, mipt)")
    p_add.add_argument("--name", required=True, help="Название вуза (например: НИУ ВШЭ)")
    p_add.add_argument("--url", required=True, help="Стартовый URL приёмной комиссии")
    p_add.add_argument("--city", help="Город")
    p_add.add_argument("--domain", action="append", default=[], help="Доп. разрешённый домен (можно несколько)")
    p_add.add_argument("--max-depth", type=int, default=3, help="Глубина обхода (по умолчанию 3)")
    p_add.add_argument("--max-pages", type=int, default=30, help="Максимум страниц (по умолчанию 30)")
    p_add.add_argument("--disabled", action="store_true", help="Добавить в выключенном состоянии")

    p_en = sub.add_parser("enable", help="Включить источник")
    p_en.add_argument("slug")

    p_dis = sub.add_parser("disable", help="Отключить источник")
    p_dis.add_argument("slug")

    p_rm = sub.add_parser("remove", help="Удалить источник")
    p_rm.add_argument("slug")

    p_imp = sub.add_parser("import-json", help="Массовый импорт источников из JSON")
    p_imp.add_argument("path")

    args = parser.parse_args()
    if args.cmd == "list":
        cmd_list(args.enabled_only)
    elif args.cmd == "add":
        cmd_add(args.slug, args.name, args.url, args.city, args.domain, args.max_depth, args.max_pages, args.disabled)
    elif args.cmd == "enable":
        with pg_db.get_conn() as conn:
            ok = pg_db.set_crawl_source_enabled(conn, args.slug, True)
        print(f"enable {args.slug}: {'OK' if ok else 'не найден'}")
    elif args.cmd == "disable":
        with pg_db.get_conn() as conn:
            ok = pg_db.set_crawl_source_enabled(conn, args.slug, False)
        print(f"disable {args.slug}: {'OK' if ok else 'не найден'}")
    elif args.cmd == "remove":
        with pg_db.get_conn() as conn:
            ok = pg_db.delete_crawl_source(conn, args.slug)
        print(f"remove {args.slug}: {'OK' if ok else 'не найден'}")
    elif args.cmd == "import-json":
        cmd_import_json(args.path)


if __name__ == "__main__":
    main()
