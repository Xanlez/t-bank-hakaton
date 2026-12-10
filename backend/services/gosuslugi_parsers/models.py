from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from .config import DB_SCHEMA


class Base(DeclarativeBase):
    metadata = MetaData(schema=DB_SCHEMA)


class Country(Base):
    __tablename__ = "countries"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True)


class Region(Base):
    __tablename__ = "regions"
    __table_args__ = (Index("idx_regions_country", "country_id"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True)
    country_id: Mapped[int] = mapped_column(BigInteger, ForeignKey(f"{DB_SCHEMA}.countries.id"))

    country: Mapped[Country] = relationship()


class City(Base):
    __tablename__ = "cities"
    __table_args__ = (
        UniqueConstraint("name", "region_id", name="cities_name_region_key"),
        Index("idx_cities_region", "region_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    region_id: Mapped[int] = mapped_column(BigInteger, ForeignKey(f"{DB_SCHEMA}.regions.id"))

    region: Mapped[Region] = relationship()


class Website(Base):
    __tablename__ = "websites"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    url: Mapped[str] = mapped_column(Text, unique=True)


class EducationLevel(Base):
    __tablename__ = "education_levels"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True)
    sort_order: Mapped[int] = mapped_column(Integer)


organization_education_levels = Table(
    "organization_education_levels",
    Base.metadata,
    Column(
        "organization_id",
        BigInteger,
        ForeignKey(f"{DB_SCHEMA}.organizations.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "education_level_id",
        BigInteger,
        ForeignKey(f"{DB_SCHEMA}.education_levels.id"),
        primary_key=True,
    ),
    Index("idx_oel_level", "education_level_id"),
)


class Organization(Base):
    __tablename__ = "organizations"
    __table_args__ = (
        Index("idx_org_city", "city_id"),
        Index("idx_org_website", "website_id"),
        Index("idx_org_parent", "parent_org_id"),
        Index("idx_org_branch", "is_branch"),
        Index("idx_org_name", "name"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(Text)
    short_title: Mapped[str | None] = mapped_column(Text)
    full_title: Mapped[str | None] = mapped_column(Text)
    city_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey(f"{DB_SCHEMA}.cities.id"))
    website_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey(f"{DB_SCHEMA}.websites.id"))
    email: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    address: Mapped[str | None] = mapped_column(Text)

    is_branch: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    is_state: Mapped[bool | None] = mapped_column(Boolean)
    parent_org_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey(f"{DB_SCHEMA}.organizations.id")
    )
    hostel_capacity: Mapped[int | None] = mapped_column(Integer)

    hostel: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    military_department: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    internship: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    scientific_laboratory: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    special_scholarships: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    partner_projects: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    necessary_equipment: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    practice_employers: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    additional_qualifications: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    financial_social_support: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    club_association: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))

    card_url: Mapped[str | None] = mapped_column(Text)

    city: Mapped[City | None] = relationship()
    website: Mapped[Website | None] = relationship()
    education_levels: Mapped[list[EducationLevel]] = relationship(
        secondary=organization_education_levels,
        order_by=EducationLevel.sort_order,
    )


class Meta(Base):
    __tablename__ = "meta"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str] = mapped_column(Text)
