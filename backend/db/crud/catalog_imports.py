"""Persist catalog jobs and transitions in PostgreSQL."""

from uuid import UUID

from sqlalchemy import case, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..models.catalog import ACTIVE_IMPORT_PREDICATE, CatalogImport
from ...schemas.admin import CatalogKind, ImportStatus


def queue_import(db: Session, kind: CatalogKind, email: str, campaign_year: int | None = None) -> CatalogImport:
    statement = insert(CatalogImport).values(
        kind=kind, requested_by=email, campaign_year=campaign_year,
        log="Задание добавлено в очередь.",
    ).on_conflict_do_update(
        index_elements=[CatalogImport.kind],
        index_where=ACTIVE_IMPORT_PREDICATE,
        set_={"kind": CatalogImport.kind},
    ).returning(CatalogImport)
    return db.scalars(statement).one()


def import_history(db: Session, kind: CatalogKind, limit: int = 30) -> list[CatalogImport]:
    return list(db.scalars(
        select(CatalogImport).where(CatalogImport.kind == kind)
        .order_by(CatalogImport.created_at.desc(), CatalogImport.id.desc()).limit(limit)
    ))


def claim_next_import(db: Session) -> CatalogImport | None:
    job = db.scalar(
        select(CatalogImport).where(CatalogImport.status == "queued")
        .order_by(CatalogImport.created_at, CatalogImport.id).limit(1).with_for_update()
    )
    if job is not None:
        job.status = "running"
        job.started_at = func.now()
        job.progress_percent = 0 if job.kind == "vuz" else None
        job.log = "Обработчик запустил импорт."
    return job


def interrupt_running_imports(db: Session) -> None:
    db.execute(update(CatalogImport).where(CatalogImport.status == "running").values(
        status="interrupted", finished_at=func.now(),
        log=func.concat("Сервис импорта перезапустился. Запусти обновление снова.\n", CatalogImport.log),
    ))


def record_import_progress(db: Session, job_id: UUID, percent: int | None, log: str | None) -> None:
    values = {}
    if percent is not None:
        values["progress_percent"] = func.greatest(CatalogImport.progress_percent, percent)
    if log is not None:
        values["log"] = log
    db.execute(update(CatalogImport).where(
        CatalogImport.id == job_id,
        CatalogImport.status == "running",
    ).values(**values))


def finish_import(db: Session, job_id: UUID, status: ImportStatus, log: str) -> None:
    statement = update(CatalogImport).where(
        CatalogImport.id == job_id, CatalogImport.status == "running",
    ).values(status=status, log=log, finished_at=func.now())
    if status == "succeeded":
        statement = statement.values(
            progress_percent=case((CatalogImport.kind == "vuz", 100), else_=CatalogImport.progress_percent),
        )
    db.execute(statement)
