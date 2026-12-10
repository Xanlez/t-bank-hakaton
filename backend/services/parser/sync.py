"""Load admission snapshots into PostgreSQL and export the knowledge base."""

import argparse
import json
import logging
import time
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

from . import build_kb
from . import db as pg_db
from .config import DATA_DIR, KB_DIR, REQUIRED_FILES, stored_source_dir


logger = logging.getLogger(__name__)


def validate_snapshot(slug: str, folder: Path) -> None:
    for name in REQUIRED_FILES[slug]:
        data = json.loads((folder / name).read_text(encoding="utf-8"))
        expected = list if name.startswith("programs_") else dict
        if not isinstance(data, expected) or not data:
            raise ValueError(f"{slug}/{name}: пустой или неполный снимок")


def collect_sources(
    staging_dir: Path, skip_scrape: bool, errors: list[str], slugs: tuple[str, ...] = tuple(REQUIRED_FILES),
) -> dict[str, Path]:
    if not skip_scrape:
        from . import scrape_msu, scrape_spbu
        scrapers = {"msu": scrape_msu.main, "spbu": scrape_spbu.main}

    sources = {}
    for slug in slugs:
        path = stored_source_dir(slug) if skip_scrape else staging_dir / slug
        try:
            if not skip_scrape:
                scrapers[slug](path)
            validate_snapshot(slug, path)
        except Exception as error:
            logger.exception("Не удалось подготовить снимок %s", slug)
            errors.append(f"{slug}: {error}")
        else:
            sources[slug] = path
    return sources


def run_sync(
    skip_scrape: bool = False, force_kb: bool = False, with_crawler: bool = False, *, only_missing: bool = False,
) -> str:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with pg_db.sync_lock():
        with pg_db.get_conn() as conn:
            slugs = tuple(REQUIRED_FILES)
            if only_missing:
                loaded = set(conn.exec_driver_sql("SELECT DISTINCT university_slug FROM programs").scalars())
                slugs = tuple(slug for slug in slugs if slug not in loaded)
                if not slugs:
                    return "success"
            run_id = conn.exec_driver_sql(
                "INSERT INTO sync_runs (started_at, status) VALUES (%s, 'running') RETURNING id",
                (pg_db.now_iso(),),
            ).scalar_one()

        counts = {"msu_programs": 0, "spbu_programs": 0, "has_changes": False}
        errors = []
        try:
            with TemporaryDirectory(prefix="sync-", dir=DATA_DIR) as staging:
                sources = collect_sources(Path(staging), skip_scrape, errors, slugs)
                if sources:
                    counts.update(pg_db.load_all_to_db(sources))
                    if not skip_scrape:
                        for slug, path in sources.items():
                            copytree(path, DATA_DIR / slug, dirs_exist_ok=True)
                    if with_crawler:
                        from . import recursive_crawler
                        recursive_crawler.run_for_universities(save_to_db=True)
                    if counts["has_changes"] or force_kb or not (KB_DIR / "universities_kb.json").is_file():
                        build_kb.build_kb()
        except Exception as error:
            logger.exception("Не удалось завершить синхронизацию")
            errors.append(str(error))

        status = "success"
        if errors:
            status = "partial" if counts["msu_programs"] or counts["spbu_programs"] else "failed"
        finished_at = pg_db.now_iso()
        with pg_db.get_conn() as conn:
            conn.exec_driver_sql(
                """
                UPDATE sync_runs
                SET finished_at = %s, status = %s, msu_programs = %s, spbu_programs = %s,
                    has_changes = %s, diff_stats = CAST(%s AS jsonb), error_message = %s
                WHERE id = %s
                """,
                (finished_at, status, counts["msu_programs"], counts["spbu_programs"], counts["has_changes"],
                 json.dumps({slug: counts.get(slug, {}) for slug in REQUIRED_FILES}, ensure_ascii=False),
                 "\n".join(errors) if errors else None, run_id),
            )

        print(f"[{finished_at}] Sync #{run_id} {status}: MSU={counts['msu_programs']}, "
              f"SPbU={counts['spbu_programs']}, has_changes={counts['has_changes']}", flush=True)
        return status


def main() -> None:
    parser = argparse.ArgumentParser(description="Синхронизация данных МГУ и СПбГУ с PostgreSQL.")
    parser.add_argument("--daemon", action="store_true", help="Повторять импорт с указанным интервалом.")
    parser.add_argument("--interval-hours", type=float, default=3, help="Интервал в часах, по умолчанию 3.")
    parser.add_argument("--skip-scrape", action="store_true", help="Импортировать готовые снимки без запросов к сайтам.")
    parser.add_argument("--force-kb", action="store_true", help="Пересобрать базу знаний даже без изменений в БД.")
    parser.add_argument("--with-crawler", action="store_true", help="Дополнить разделы детерминированным рекурсивным краулером.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if not args.daemon:
        raise SystemExit(0 if run_sync(args.skip_scrape, args.force_kb, args.with_crawler) == "success" else 1)

    interval = max(60, int(args.interval_hours * 3600))
    while True:
        run_sync(args.skip_scrape, args.force_kb, args.with_crawler)
        time.sleep(interval)


if __name__ == "__main__":
    main()
