"""Consume catalog imports from PostgreSQL independently of the HTTP service."""

from time import sleep

from sqlalchemy import Connection, func, select
from sqlalchemy.orm import Session

from ..db.schema import prepare_database
from ..db.session import create_database_engine
from ..db.crud.catalog_imports import (
    claim_next_import,
    finish_import,
    interrupt_running_imports,
    record_import_progress,
)
from .catalog_process import run_import


WORKER_LOCK = 40351971


def process_jobs(connection: Connection, backend_pid: int) -> None:
    with Session(connection) as db, db.begin():
        interrupt_running_imports(db)

    while True:
        with Session(connection) as db, db.begin():
            job = claim_next_import(db)
            if job is not None:
                job_id, kind, campaign_year = job.id, job.kind, job.campaign_year
        if job is None:
            sleep(2)
            continue

        print(f"Запущен импорт {kind}, задание {job_id}.")

        def heartbeat(percent: int | None, log: str | None) -> None:
            with Session(connection) as db, db.begin():
                # Advisory locks live on the original PostgreSQL connection.
                if db.scalar(select(func.pg_backend_pid())) != backend_pid:
                    raise RuntimeError("Потеряно подключение к PostgreSQL, на котором держалась блокировка импорта.")
                if percent is not None or log is not None:
                    record_import_progress(db, job_id, percent, log)

        try:
            status, log = run_import(kind, heartbeat, campaign_year=campaign_year)
        except OSError as error:
            status, log = "failed", "Не удалось запустить парсер."
            print(f"{log} Тип ошибки: {type(error).__name__}.")
        with Session(connection) as db, db.begin():
            if db.scalar(select(func.pg_backend_pid())) != backend_pid:
                raise RuntimeError("Потеряно подключение к PostgreSQL, на котором держалась блокировка импорта.")
            finish_import(db, job_id, status, log)
        print(f"Импорт {kind}, задание {job_id}: {status}.")


def main() -> None:
    print("Обработчик импорта подключается к PostgreSQL.")
    engine = create_database_engine()
    try:
        prepare_database(engine)
        with engine.connect() as connection:
            acquired = connection.scalar(select(func.pg_try_advisory_lock(WORKER_LOCK)))
            if not acquired:
                print("Ожидаем освобождения блокировки другим обработчиком импорта.")
            while not acquired:
                connection.commit()
                sleep(5)
                acquired = connection.scalar(select(func.pg_try_advisory_lock(WORKER_LOCK)))
            backend_pid = connection.scalar(select(func.pg_backend_pid()))
            connection.commit()
            print("Обработчик импорта готов принимать задания.")
            process_jobs(connection, backend_pid)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
