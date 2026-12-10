import logging
import os
import re
from argparse import ArgumentParser
from pathlib import Path
from posixpath import normpath
from urllib.parse import unquote, urlsplit

from psycopg.types.json import Jsonb

from .facts import extract_facts
from .vk import vacancy_text
from .db import connect, prepare_database


logger = logging.getLogger(__name__)
INTERNSHIP_TERMS = re.compile(r"стажир|стаж[её]р|internship", re.IGNORECASE)


def allowed_url(candidate: str, root: str) -> bool:
    url, source = urlsplit(candidate), urlsplit(root)
    prefix = source.path.rstrip("/")
    # The Yandex catalog links to its internship tracks next to /internship.
    if source.netloc == "yandex.ru" and prefix == "/yaintern/internship":
        prefix = "/yaintern"
    path = normpath(unquote(url.path))
    return (
        url.scheme == "https"
        and url.netloc == source.netloc
        and (not prefix or path == prefix or path.startswith(prefix + "/"))
    )


def sync_source(source: dict) -> int:
    from ..parser.recursive_crawler import crawl_recursive

    root = source["url"]
    ca_bundle = (
        (os.getenv("TSTART_CA_BUNDLE") or str(Path(__file__).with_name("tstart-root-ca.pem")))
        if urlsplit(root).netloc == "education.tbank.ru"
        else None
    )
    result = crawl_recursive(root, max_depth=2, max_pages=25, timeout_sec=20 if source["slug"] == "vk" else 8,
                             url_allowed=lambda url: allowed_url(url, root), ca_bundle=ca_bundle,
                             text_blocks=True, excerpt_limit=30000, extra_html_text=vacancy_text if source["slug"] == "vk" else None)
    pages = result["pages"]
    if not pages:
        raise RuntimeError("Краулер не получил стартовую страницу.")
    first = pages[0]
    if first["status"] != "ok":
        raise RuntimeError(f"Ошибка загрузки стартовой страницы: {first['error']}")
    if not first["excerpt"]:
        raise RuntimeError("Краулер не смог извлечь текст стартовой страницы.")

    rows = []
    for page in pages:
        if page["status"] != "ok" or not page["excerpt"]:
            continue
        facts = extract_facts(page["excerpt"])
        if page["depth"] == 0 and source["slug"] in {"ozon", "vk"} and not facts:
            raise RuntimeError(f"На стартовой странице {source['name']} не удалось извлечь условия стажировки.")
        if page["depth"] and (not facts or not INTERNSHIP_TERMS.search(page["title"])):
            continue
        searchable_text = "\n".join(dict.fromkeys(fact for group in facts.values() for fact in group))
        rows.append((source["slug"], page["url"], page["title"],
                     searchable_text or page["excerpt"][:600], Jsonb(facts)))
    failed_urls = [page["url"] for page in pages if page["status"] == "error"]
    with connect() as conn:
        current = conn.execute("""
            SELECT url, enabled FROM internship_sources WHERE slug = %s FOR UPDATE
            """, (source["slug"],)).fetchone()
        if current != {"url": root, "enabled": True}:
            return 0
        with conn.cursor() as cursor:
            cursor.executemany("""
                INSERT INTO internship_pages (source_slug, url, title, excerpt, facts)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (source_slug, url) DO UPDATE SET
                    title = EXCLUDED.title, excerpt = EXCLUDED.excerpt, facts = EXCLUDED.facts, fetched_at = now(), is_snapshot = false
                """, rows)
        # Keep previous copies of pages whose requests failed during this run.
        retained = [row[1] for row in rows] + failed_urls
        conn.execute("""
            DELETE FROM internship_pages WHERE source_slug = %s AND NOT (url = ANY(%s))
            """, (source["slug"], retained))
    for url in failed_urls:
        logger.warning("Не удалось обновить страницу %s", url)
    return len(rows)


def main():
    parser = ArgumentParser(description="Сбор стажировок с доверенных источников")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    crawl = commands.add_parser("sync")
    crawl.add_argument("--slug")
    add = commands.add_parser("add")
    add.add_argument("slug")
    add.add_argument("name")
    add.add_argument("url")
    for command in ("enable", "disable"):
        commands.add_parser(command).add_argument("slug")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    with connect() as conn:
        prepare_database(conn)
        if args.command == "add":
            url = urlsplit(args.url)
            if (not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", args.slug)
                    or url.scheme != "https" or not url.hostname or url.netloc != url.hostname
                    or url.query or url.fragment or not args.name.strip()):
                parser.error("Укажи slug, название и HTTPS-адрес раздела стажировок.")
            normalized = url.geturl()
            with conn.transaction():
                changed = conn.execute("""
                    INSERT INTO internship_sources (slug, name, url) VALUES (%s, %s, %s)
                    ON CONFLICT (slug) DO UPDATE SET name = EXCLUDED.name, url = EXCLUDED.url
                    WHERE internship_sources.url = EXCLUDED.url
                    """, (args.slug, args.name, normalized))
                if not changed.rowcount:
                    parser.error("Этот slug уже закреплён за другим URL.")
            return
        if args.command in {"enable", "disable"}:
            updated = conn.execute("UPDATE internship_sources SET enabled = %s WHERE slug = %s",
                                   (args.command == "enable", args.slug))
            if not updated.rowcount:
                parser.error("Источник не найден.")
            return
        sources = conn.execute("SELECT slug, name, url, enabled FROM internship_sources ORDER BY slug").fetchall()

    if args.command == "list":
        for source in sources:
            print(source["slug"], source["name"], source["url"], "включён" if source["enabled"] else "выключен")
        return
    selected = [s for s in sources if s["enabled"] and args.slug in (None, s["slug"])]
    if not selected:
        parser.error("Нет включённых источников для обхода.")
    failed = False
    for source in selected:
        try:
            count = sync_source(source)
        except Exception:
            logger.exception("Не удалось обновить %s", source["slug"])
            failed = True
        else:
            logger.info("%s: обновлено страниц %s", source["slug"], count)
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
