from __future__ import annotations

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Identity, Index, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .. import VUZ_SCHEMA
from .base import Base


class AdmissionEvent(Base):
    """Этап приёмной кампании: приём документов, зачисление, договоры."""

    __tablename__ = "admission_events"
    __table_args__ = (
        Index("idx_vuz_events_org", "organization_id"),
        Index("idx_vuz_events_start", "start_event"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    organization_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{VUZ_SCHEMA}.organizations.id", ondelete="CASCADE")
    )
    education_level_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey(f"{VUZ_SCHEMA}.education_levels.id")
    )
    education_form_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey(f"{VUZ_SCHEMA}.education_forms.id")
    )
    place_type_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey(f"{VUZ_SCHEMA}.place_types.id")
    )
    start_event: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_event: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stage_admission_id: Mapped[int | None] = mapped_column(Integer)
    stage_admission_name: Mapped[str | None] = mapped_column(Text)


class OrganizationLink(Base):
    """Полезные ссылки карточки вуза: правила приёма, олимпиады, VK и т.п."""

    __tablename__ = "organization_links"
    __table_args__ = (
        UniqueConstraint("organization_id", "key", name="organization_links_key"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    organization_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{VUZ_SCHEMA}.organizations.id", ondelete="CASCADE")
    )
    key: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)


class Meta(Base):
    __tablename__ = "meta"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str] = mapped_column(Text)
