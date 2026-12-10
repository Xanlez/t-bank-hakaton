from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, Index, SmallInteger, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


ACTIVE_IMPORT_PREDICATE = text("status IN ('queued', 'running')")


class ManualOrganization(Base):
    __tablename__ = "manual_organizations"
    __table_args__ = (CheckConstraint("kind IN ('vuz', 'spo')"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kind: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    city: Mapped[str] = mapped_column(Text)
    region: Mapped[str] = mapped_column(Text)
    website: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CatalogImport(Base):
    __tablename__ = "catalog_imports"
    __table_args__ = (
        CheckConstraint("kind IN ('vuz', 'spo')"),
        CheckConstraint("status IN ('queued', 'running', 'succeeded', 'warning', 'failed', 'interrupted')"),
        Index("one_active_catalog_import_per_kind", "kind", unique=True,
              postgresql_where=ACTIVE_IMPORT_PREDICATE),
        Index("catalog_import_history", "kind", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kind: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="queued")
    campaign_year: Mapped[int | None] = mapped_column(SmallInteger)
    requested_by: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    progress_percent: Mapped[int | None] = mapped_column(SmallInteger)
    log: Mapped[str | None] = mapped_column(Text)
