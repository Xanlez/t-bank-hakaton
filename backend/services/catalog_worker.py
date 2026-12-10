"""Process admin catalog imports independently of the HTTP service."""

import os
import re
import subprocess
import sys
from tempfile import TemporaryFile
from time import monotonic, sleep

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..db.admin_models import CatalogImport
from ..db.session import create_database_engine, prepare_database


COMMANDS = {
    "vuz": ("backend.services.gosuslugi_parsers.build_vuznavigator", "--no-json"),
    "spo": ("backend.services.gosuslugi_parsers.build_sponavigator",),
}
SUMMARY = re.compile(
    r"(?:Вузов в списке|Организаций|Записей программ|"
    r"(?:записано организаций|организаций записано|записано программ|этапов приёма) за прогон|"
    r"пропущено (?:записей|программ без организации)): \d+"
)
MISSING = re.compile(r"без данных ([1-9]\d*)\)")
FAILURE_DETAILS = {
    "Не удалось подключиться к PostgreSQL:": "Не удалось подключиться к PostgreSQL.",
    "Ошибка записи в PostgreSQL:": "Ошибка записи в PostgreSQL.",
    "Не удалось получить ": "Источник Госуслуг не ответил или вернул ошибку.",
    "Список пуст.": "Источник вернул пустой список вузов.",
}
WORKER_LOCK = 40351971
PROGRESS = re.compile(r"^Обработано вузов: (\d+)/(\d+)$".encode(), re.MULTILINE)


def run_import(kind: str, report_progress) -> tuple[str, str]:
    # The catalog endpoint reads the site's database, so this worker writes there too.
    environment = {**os.environ, "PARSER_DATABASE_URL": os.environ["DATABASE_URL"]}
    with TemporaryFile(mode="w+b") as output:
        with subprocess.Popen(
                [sys.executable, "-m", *COMMANDS[kind]],
                env=environment, stdout=output, stderr=subprocess.STDOUT,
        ) as process:
            deadline = monotonic() + 7200
            offset = 0
            pending = b""
            previous = 0
            try:
                while process.poll() is None:
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        return "interrupted", "Превышено время импорта (2 часа). Часть данных могла сохраниться."
                    try:
                        process.wait(timeout=min(2, remaining))
                    except subprocess.TimeoutExpired:
                        if kind == "vuz":
                            new_output = os.pread(output.fileno(), 65536, offset)
                            offset += len(new_output)
                            lines, separator, pending = (pending + new_output).rpartition(b"\n")
                            if separator:
                                matches = list(PROGRESS.finditer(lines))
                                if matches:
                                    done, total = map(int, matches[-1].groups())
                                    percent = min(99, done * 100 // total) if total else 0
                                    if percent > previous:
                                        report_progress(percent)
                                        previous = percent
            finally:
                if process.poll() is None:
                    process.kill()
            returncode = process.returncode

        output.seek(0)
        summaries = {}
        hint = None
        incomplete = False
        for line in output:
            message = line.decode("utf-8", errors="replace").strip()
            if SUMMARY.fullmatch(message):
                summaries[message.partition(":")[0]] = message
                if message.startswith("пропущено") and not message.endswith(": 0"):
                    incomplete = True
            if MISSING.search(message):
                incomplete = True
            for prefix, description in FAILURE_DETAILS.items():
                if message.startswith(prefix):
                    hint = description

    if returncode:
        status = "failed"
        outcome = f"Парсер завершился с кодом {returncode}. Часть данных могла сохраниться."
        if hint:
            outcome = f"{hint} {outcome}"
    elif incomplete:
        status = "warning"
        outcome = "Импорт завершён. Некоторые записи не удалось получить или сохранить."
    else:
        status = "succeeded"
        outcome = "Импорт завершён."
    return status, "\n".join([outcome, *summaries.values()])


def process_jobs(connection) -> None:
    with Session(connection) as db, db.begin():
        db.execute(update(CatalogImport).where(CatalogImport.status == "running").values(
            status="interrupted", finished_at=func.now(),
            log="Сервис импорта перезапустился. Часть данных могла сохраниться.",
        ))

    while True:
        with Session(connection) as db, db.begin():
            job = db.scalar(select(CatalogImport).where(CatalogImport.status == "queued")
                            .order_by(CatalogImport.created_at, CatalogImport.id).limit(1).with_for_update())
            if job:
                job_id, kind = job.id, job.kind
                job.status = "running"
                job.started_at = func.now()
                job.progress_percent = 0 if kind == "vuz" else None
        if job is None:
            sleep(2)
            continue

        def report_progress(percent: int) -> None:
            with Session(connection) as db, db.begin():
                db.execute(update(CatalogImport).where(CatalogImport.id == job_id).values(progress_percent=percent))

        try:
            status, log = run_import(kind, report_progress)
        except OSError:
            status, log = "failed", "Не удалось запустить парсер."
        with Session(connection) as db, db.begin():
            completed = kind == "vuz" and status in {"succeeded", "warning"}
            db.execute(update(CatalogImport).where(CatalogImport.id == job_id).values(
                status=status, log=log, finished_at=func.now(),
                progress_percent=100 if completed else CatalogImport.progress_percent,
            ))


def main() -> None:
    engine = create_database_engine()
    try:
        prepare_database(engine)
        with engine.connect() as connection:
            while not connection.scalar(select(func.pg_try_advisory_lock(WORKER_LOCK))):
                connection.commit()
                sleep(5)
            connection.commit()
            process_jobs(connection)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
