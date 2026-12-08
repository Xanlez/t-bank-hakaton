#!/usr/bin/env python3
"""Periodic synchronization pipeline: scrape MSU & SPbU -> update MongoDB -> rebuild KB."""

import argparse
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_kb
import db as mongo_db
import scrape_msu
import scrape_spbu


def run_sync(skip_scrape: bool = False) -> None:
    started_at = mongo_db.now_iso()
    client, db = mongo_db.get_db()
    run_id = db.sync_runs.insert_one({"started_at": started_at, "status": "running"}).inserted_id
    client.close()

    msu_count = 0
    spbu_count = 0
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
        msu_count, spbu_count = mongo_db.load_all_to_db()
        build_kb.build_kb()
    except Exception as e:
        errors.append(f"MongoDB/KB load error: {e}")
        traceback.print_exc()

    if errors:
        status = "partial" if (msu_count or spbu_count) else "failed"

    finished_at = mongo_db.now_iso()
    client, db = mongo_db.get_db()
    db.sync_runs.update_one(
        {"_id": run_id},
        {
            "$set": {
                "finished_at": finished_at,
                "status": status,
                "msu_programs": msu_count,
                "spbu_programs": spbu_count,
                "error_message": "\n".join(errors) if errors else None,
            }
        },
    )
    client.close()
    print(f"[{finished_at}] Sync {run_id} {status}: MSU={msu_count}, SPbU={spbu_count}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync MSU & SPbU admission data to MongoDB and KB.")
    parser.add_argument("--daemon", action="store_true", help="Run continuously on a schedule.")
    parser.add_argument("--interval-hours", type=float, default=3.0, help="Sync interval in hours (default: 3).")
    parser.add_argument("--skip-scrape", action="store_true", help="Skip web scraping and reload MongoDB/KB from local JSON.")
    args = parser.parse_args()

    if not args.daemon:
        run_sync(skip_scrape=args.skip_scrape)
        return

    interval_sec = max(60, int(args.interval_hours * 3600))
    print(f"Starting sync daemon: interval = {args.interval_hours}h ({interval_sec}s)")
    while True:
        run_sync(skip_scrape=args.skip_scrape)
        print(f"Sleeping {interval_sec}s until next sync...")
        time.sleep(interval_sec)


if __name__ == "__main__":
    main()
