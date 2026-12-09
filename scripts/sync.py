#!/usr/bin/env python3
"""Periodic synchronization pipeline: scrape MSU & SPbU -> hash-diff PostgreSQL -> rebuild KB."""

import argparse
import sys
import time
import traceback
from pathlib import Path

from psycopg.types.json import Jsonb

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_kb
import db as pg_db
import scrape_msu
import scrape_spbu


def run_sync(skip_scrape: bool = False, force_kb: bool = False) -> None:
    started_at = pg_db.now_iso()
    with pg_db.get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO sync_runs (started_at, status) VALUES (%s, %s) RETURNING id",
                (started_at, "running"),
            )
            run_id = cur.fetchone()["id"]
        conn.commit()

    msu_count = 0
    spbu_count = 0
    has_changes = False
    diff_stats = {}
    status = "success"
    errors = []

    if not skip_scrape:
        try:
            scrape_msu.main()
        except Exception as e:
            errors.append(f"MSU scrape error: {e}")
            traceback.print_exc()

        try:
            scrape_spbu.main()
        except Exception as e:
            errors.append(f"SPbU scrape error: {e}")
            traceback.print_exc()

    try:
        res = pg_db.load_all_to_db()
        msu_count = res["msu_programs"]
        spbu_count = res["spbu_programs"]
        has_changes = res["has_changes"]
        diff_stats = {"msu": res["msu"], "spbu": res["spbu"]}
        if has_changes or force_kb:
            build_kb.build_kb()
    except Exception as e:
        errors.append(f"PostgreSQL/KB load error: {e}")
        traceback.print_exc()

    if errors:
        status = "partial" if (msu_count or spbu_count) else "failed"

    finished_at = pg_db.now_iso()
    with pg_db.get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE sync_runs
                SET finished_at = %s, status = %s, msu_programs = %s, spbu_programs = %s,
                    has_changes = %s, diff_stats = %s, error_message = %s
                WHERE id = %s
                """,
                (
                    finished_at,
                    status,
                    msu_count,
                    spbu_count,
                    has_changes,
                    Jsonb(diff_stats),
                    "\n".join(errors) if errors else None,
                    run_id,
                ),
            )
        conn.commit()

    print(f"[{finished_at}] Sync #{run_id} {status}: MSU={msu_count}, SPbU={spbu_count}, has_changes={has_changes}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync MSU & SPbU admission data to PostgreSQL and KB.")
    parser.add_argument("--daemon", action="store_true", help="Run continuously on a schedule.")
    parser.add_argument("--interval-hours", type=float, default=3.0, help="Sync interval in hours (default: 3).")
    parser.add_argument("--skip-scrape", action="store_true", help="Skip web scraping and reload PostgreSQL/KB from local JSON.")
    parser.add_argument("--force-kb", action="store_true", help="Rebuild knowledge base even if no hash changes detected.")
    args = parser.parse_args()

    if not args.daemon:
        run_sync(skip_scrape=args.skip_scrape, force_kb=args.force_kb)
        return

    interval_sec = max(60, int(args.interval_hours * 3600))
    print(f"Starting sync daemon: interval = {args.interval_hours}h ({interval_sec}s)")
    while True:
        run_sync(skip_scrape=args.skip_scrape, force_kb=args.force_kb)
        print(f"Sleeping {interval_sec}s until next sync...")
        time.sleep(interval_sec)


if __name__ == "__main__":
    main()
