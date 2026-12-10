"""Общие операции загрузки для парсеров навигаторов Госуслуг (SQLAlchemy)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session


def ensure_id(
    session: Session,
    model,
    values: dict,
    key_columns: list[str],
    refresh: list[str] | None = None,
) -> int:
    """Возвращает id записи справочника, вставляя её при отсутствии."""
    stmt = pg_insert(model).values(**values)
    target = [getattr(model, column) for column in key_columns]
    if refresh:
        stmt = stmt.on_conflict_do_update(
            index_elements=target,
            set_={column: stmt.excluded[column] for column in refresh},
        )
    else:
        stmt = stmt.on_conflict_do_nothing(index_elements=target)

    row_id = session.execute(stmt.returning(model.id)).scalar_one_or_none()
    if row_id is not None:
        return row_id

    conditions = [getattr(model, column) == values[column] for column in key_columns]
    return session.execute(select(model.id).where(*conditions)).scalar_one()


def upsert_rows(
    session: Session,
    model,
    rows: list[dict],
    conflict_columns: list[str],
    update_columns: list[str] | None = None,
) -> int:
    """Вставляет строки и обновляет существующие по ключу конфликта.

    Передаёт ``rows`` как executemany, чтобы не упереться в лимит 65535
    bind-параметров PostgreSQL на больших выгрузках.
    """
    if not rows:
        return 0
    stmt = pg_insert(model)
    target = [getattr(model, column) for column in conflict_columns]
    if update_columns is None:
        update_columns = [
            column.name for column in model.__table__.columns if column.name not in conflict_columns
        ]
    stmt = stmt.on_conflict_do_update(
        index_elements=target,
        set_={column: stmt.excluded[column] for column in update_columns},
    )
    session.execute(stmt, rows)
    return len(rows)


def chunked(items: list, size: int = 1000):
    for start in range(0, len(items), size):
        yield items[start:start + size]
