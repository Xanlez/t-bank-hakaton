from __future__ import annotations

from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, Column, ForeignKey, Identity, Index, Integer, Numeric, Table, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .. import VUZ_SCHEMA
from .base import Base
from .organizations import EducationLevel, Organization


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
        BigInteger, ForeignKey(f"{VUZ_SCHEMA}.specialties.id")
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
        ForeignKey(f"{VUZ_SCHEMA}.programs.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "direction_id",
        BigInteger,
        ForeignKey(f"{VUZ_SCHEMA}.directions.id", ondelete="CASCADE"),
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
        ForeignKey(f"{VUZ_SCHEMA}.programs.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "variant_id",
        BigInteger,
        ForeignKey(f"{VUZ_SCHEMA}.program_variants.id", ondelete="CASCADE"),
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
        BigInteger, ForeignKey(f"{VUZ_SCHEMA}.organizations.id", ondelete="CASCADE")
    )
    specialty_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey(f"{VUZ_SCHEMA}.specialties.id")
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
