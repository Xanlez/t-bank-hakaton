from __future__ import annotations

from sqlalchemy import BigInteger, Boolean, ForeignKey, Identity, Index, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .. import SPO_SCHEMA
from .base import Base


class Region(Base):
    __tablename__ = "regions"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True)


class City(Base):
    __tablename__ = "cities"
    __table_args__ = (
        UniqueConstraint("name", "region_id", name="spo_cities_name_region_key"),
        Index("idx_spo_cities_region", "region_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    region_id: Mapped[int] = mapped_column(BigInteger, ForeignKey(f"{SPO_SCHEMA}.regions.id"))

    region: Mapped[Region] = relationship()


class Organization(Base):
    __tablename__ = "organizations"
    __table_args__ = (
        Index("idx_spo_org_city", "city_id"),
        Index("idx_spo_org_region", "region_id"),
    )

    okpo: Mapped[str] = mapped_column(Text, primary_key=True)
    gos_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    oktmo: Mapped[str | None] = mapped_column(Text)
    ogrn: Mapped[str | None] = mapped_column(Text)
    short_title: Mapped[str] = mapped_column(Text)
    full_title: Mapped[str | None] = mapped_column(Text)
    city_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey(f"{SPO_SCHEMA}.cities.id"))
    region_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey(f"{SPO_SCHEMA}.regions.id"))
    phone: Mapped[str | None] = mapped_column(Text)
    address: Mapped[str | None] = mapped_column(Text)
    address_normalized: Mapped[str | None] = mapped_column(Text)
    hostel_provided: Mapped[bool | None] = mapped_column(Boolean)
    hostel_capacity: Mapped[int | None] = mapped_column(Integer)
    has_budget_places: Mapped[bool | None] = mapped_column(Boolean)
    filial: Mapped[bool | None] = mapped_column(Boolean)
    visually_impaired: Mapped[bool | None] = mapped_column(Boolean)
    blind_accessible: Mapped[bool | None] = mapped_column(Boolean)
    hearing_accessible: Mapped[bool | None] = mapped_column(Boolean)
    speech_accessible: Mapped[bool | None] = mapped_column(Boolean)
    mobility_accessible: Mapped[bool | None] = mapped_column(Boolean)

    city: Mapped[City | None] = relationship()
    region: Mapped[Region | None] = relationship()
