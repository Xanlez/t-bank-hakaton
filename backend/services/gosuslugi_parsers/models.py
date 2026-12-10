from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    Numeric,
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


class Specialty(Base):
    """Укрупнённая специальность (ОКСО): ``oksoCode`` / ``oksoName``."""

    __tablename__ = "specialties"
    __table_args__ = (Index("idx_vuz_specialties_name", "name"),)

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    code: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    okso_id: Mapped[int | None] = mapped_column(Integer)


class Direction(Base):
    """Направление подготовки внутри специальности (``directions``)."""

    __tablename__ = "directions"
    __table_args__ = (
        Index("idx_vuz_directions_specialty", "specialty_id"),
        Index("idx_vuz_directions_name", "name"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    code: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    gos_id: Mapped[int | None] = mapped_column(BigInteger)
    specialty_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey(f"{DB_SCHEMA}.specialties.id")
    )

    specialty: Mapped[Specialty | None] = relationship()


class EducationForm(Base):
    """Справочник форм обучения: 1 очная, 2 очно-заочная, 3 заочная."""

    __tablename__ = "education_forms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(Text, unique=True)


class PlaceType(Base):
    """Справочник типов мест: КЦП, особая/отдельная/целевая квота, платные."""

    __tablename__ = "place_types"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(Text, unique=True)


class ProgramVariant(Base):
    """Конкретная образовательная программа внутри направления."""

    __tablename__ = "program_variants"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(Text)
    study_duration: Mapped[int | None] = mapped_column(Integer)


program_directions = Table(
    "program_directions",
    Base.metadata,
    Column(
        "program_id",
        BigInteger,
        ForeignKey(f"{DB_SCHEMA}.programs.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "direction_id",
        BigInteger,
        ForeignKey(f"{DB_SCHEMA}.directions.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Index("idx_vuz_pd_direction", "direction_id"),
)


program_variants_link = Table(
    "program_variants_link",
    Base.metadata,
    Column(
        "program_id",
        BigInteger,
        ForeignKey(f"{DB_SCHEMA}.programs.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "variant_id",
        BigInteger,
        ForeignKey(f"{DB_SCHEMA}.program_variants.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Index("idx_vuz_pv_variant", "variant_id"),
)


class Program(Base):
    """Предложение вуза: специальность + форма + места + цена за год."""

    __tablename__ = "programs"
    __table_args__ = (
        Index("idx_vuz_programs_org", "organization_id"),
        Index("idx_vuz_programs_specialty", "specialty_id"),
        Index("idx_vuz_programs_level", "education_level_id"),
        Index("idx_vuz_programs_form", "education_form_id"),
        Index("idx_vuz_programs_place", "place_type_id"),
        Index("idx_vuz_programs_cost", "cost_of_study"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    organization_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{DB_SCHEMA}.organizations.id", ondelete="CASCADE")
    )
    specialty_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey(f"{DB_SCHEMA}.specialties.id")
    )
    education_level_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey(f"{DB_SCHEMA}.education_levels.id")
    )
    education_form_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey(f"{DB_SCHEMA}.education_forms.id")
    )
    place_type_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey(f"{DB_SCHEMA}.place_types.id")
    )

    number_places: Mapped[int | None] = mapped_column(Integer)
    cost_of_study: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    cost_of_study_foreigner: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    stage_admission_id: Mapped[int | None] = mapped_column(Integer)

    attaching_portfolio: Mapped[bool | None] = mapped_column(Boolean)
    medical_examination: Mapped[bool | None] = mapped_column(Boolean)
    for_foreigners: Mapped[bool | None] = mapped_column(Boolean)
    only_for_vo: Mapped[bool | None] = mapped_column(Boolean)
    only_for_spo: Mapped[bool | None] = mapped_column(Boolean)
    second_education_arts: Mapped[bool | None] = mapped_column(Boolean)
    approved_foiv: Mapped[bool | None] = mapped_column(Boolean)
    # Бейджи витрины: ds / topDs / topDsStar = Data Science, топ Data Science,
    # топ Data Science со звездой (CSS-классы tag-data-science-*).
    data_science: Mapped[bool | None] = mapped_column(Boolean)
    top_data_science: Mapped[bool | None] = mapped_column(Boolean)
    top_data_science_star: Mapped[bool | None] = mapped_column(Boolean)

    organization: Mapped[Organization] = relationship()
    specialty: Mapped[Specialty | None] = relationship()
    education_level: Mapped[EducationLevel | None] = relationship()
    education_form: Mapped[EducationForm | None] = relationship()
    place_type: Mapped[PlaceType | None] = relationship()
    directions: Mapped[list[Direction]] = relationship(
        secondary=program_directions, order_by=Direction.code
    )
    variants: Mapped[list[ProgramVariant]] = relationship(secondary=program_variants_link)


class AdmissionEvent(Base):
    """Этап приёмной кампании: приём документов, зачисление, договоры."""

    __tablename__ = "admission_events"
    __table_args__ = (
        Index("idx_vuz_events_org", "organization_id"),
        Index("idx_vuz_events_start", "start_event"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    organization_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey(f"{DB_SCHEMA}.organizations.id", ondelete="CASCADE")
    )
    education_level_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey(f"{DB_SCHEMA}.education_levels.id")
    )
    education_form_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey(f"{DB_SCHEMA}.education_forms.id")
    )
    place_type_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey(f"{DB_SCHEMA}.place_types.id")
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
        BigInteger, ForeignKey(f"{DB_SCHEMA}.organizations.id", ondelete="CASCADE")
    )
    key: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)


class Meta(Base):
    __tablename__ = "meta"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str] = mapped_column(Text)
