#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Заполняет PostgreSQL данными обоих навигаторов Госуслуг.

Последовательно запускает:
  backend.services.gosuslugi_parsers.build_vuznavigator
  backend.services.gosuslugi_parsers.build_sponavigator

Запуск из корня проекта (нужен venv с psycopg):
    .venv\\Scripts\\python scripts\\fill_navigators_db.py
    .venv\\Scripts\\python scripts\\fill_navigators_db.py --only spo
    .venv\\Scripts\\python scripts\\fill_navigators_db.py --dry-run
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PARSERS = {
    "vuz": (
        "vuznavigator",
        [
            "-m",
            "backend.services.gosuslugi_parsers.build_vuznavigator",
            "--no-json",
        ],
    ),
    "spo": (
        "sponavigator",
        ["-m", "backend.services.gosuslugi_parsers.build_sponavigator"],
    ),
}


def selected_parsers(only: str | None) -> list[tuple[str, str, list[str]]]:
    if only:
        return [(only, *PARSERS[only])]
    return [(key, *value) for key, value in PARSERS.items()]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Заполнить PostgreSQL данными vuznavigator и sponavigator."
    )
    parser.add_argument("--only", choices=sorted(PARSERS), help="запустить только один парсер")
    parser.add_argument("--dry-run", action="store_true", help="показать команды, ничего не запуская")
    args = parser.parse_args()

    if not args.dry_run:
        import backend.services.gosuslugi_parsers.config  # noqa: F401
        from backend.services.gosuslugi_parsers.db_utils import resolve_database_url

        resolve_database_url()

    failures: list[str] = []
    for _key, title, module_args in selected_parsers(args.only):
        command = [sys.executable, *module_args]
        print(f"\n=== {title} ===", flush=True)
        if args.dry_run:
            print(" ".join(command))
            continue
        started = time.monotonic()
        result = subprocess.run(command, cwd=ROOT)
        elapsed = time.monotonic() - started
        if result.returncode:
            failures.append(title)
            print(f"!!! {title}: код {result.returncode} за {elapsed:.0f} с", file=sys.stderr)
        else:
            print(f"--- {title}: успешно за {elapsed:.0f} с", flush=True)

    if failures:
        print("\nНе удалось заполнить: " + ", ".join(failures), file=sys.stderr)
        return 1
    if args.only:
        print(f"\nГотово: схема {selected_parsers(args.only)[0][1]} заполнена.")
    else:
        print("\nГотово: схемы vuznavigator и sponavigator заполнены.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
