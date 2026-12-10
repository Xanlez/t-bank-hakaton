from __future__ import annotations

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from .config import SPO_DB_SCHEMA


class Base(DeclarativeBase):
    metadata = MetaData(schema=SPO_DB_SCHEMA)


class Meta(Base):
    __tablename__ = "meta"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str] = mapped_column(Text)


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
    region_id: Mapped[int] = mapped_column(BigInteger, ForeignKey(f"{SPO_DB_SCHEMA}.regions.id"))

    region: Mapped[Region] = relationship()


class EducationLevel(Base):
    __tablename__ = "education_levels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(Text, unique=True)


class AdmissionBase(Base):
    __tablename__ = "admission_bases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(Text, unique=True)


class FormEducation(Base):
    __tablename__ = "form_education"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    code: Mapped[int] = mapped_column(Integer, unique=True)
    name: Mapped[str] = mapped_column(Text)


class FormPayment(Base):
    __tablename__ = "form_payment"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    code: Mapped[int] = mapped_column(Integer, unique=True)
    name: Mapped[str] = mapped_column(Text)


class BudgetLevel(Base):
    __tablename__ = "budget_levels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    code: Mapped[int] = mapped_column(Integer, unique=True)
    name: Mapped[str] = mapped_column(Text)


class Specialty(Base):
    __tablename__ = "specialties"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    code: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    okso_id: Mapped[int | None] = mapped_column(Integer)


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
    city_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey(f"{SPO_DB_SCHEMA}.cities.id"))
    region_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey(f"{SPO_DB_SCHEMA}.regions.id"))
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


class Program(Base):
    __tablename__ = "programs"
    __table_args__ = (
        Index("idx_spo_programs_org", "organization_id"),
        Index("idx_spo_programs_specialty", "specialty_id"),
        Index("idx_spo_programs_form_edu", "form_education_id"),
        Index("idx_spo_programs_form_pay", "form_payment_id"),
        Index("idx_spo_programs_level", "level_id"),
        Index("idx_spo_programs_base", "admission_base_id"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    organization_id: Mapped[str] = mapped_column(
        Text, ForeignKey(f"{SPO_DB_SCHEMA}.organizations.okpo", ondelete="CASCADE")
    )
    specialty_id: Mapped[int] = mapped_column(BigInteger, ForeignKey(f"{SPO_DB_SCHEMA}.specialties.id"))
    level_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey(f"{SPO_DB_SCHEMA}.education_levels.id")
    )
    admission_base_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey(f"{SPO_DB_SCHEMA}.admission_bases.id")
    )
    form_education_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey(f"{SPO_DB_SCHEMA}.form_education.id")
    )
    form_payment_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey(f"{SPO_DB_SCHEMA}.form_payment.id")
    )
    budget_level_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey(f"{SPO_DB_SCHEMA}.budget_levels.id")
    )
    number_places: Mapped[int | None] = mapped_column(Integer)
    term_study: Mapped[str | None] = mapped_column(Text)
    passing_score: Mapped[float | None] = mapped_column(Float)
    cost_of_study: Mapped[float | None] = mapped_column(Float)
    entrance_test: Mapped[bool | None] = mapped_column(Boolean)
    medical_certificate: Mapped[bool | None] = mapped_column(Boolean)
    target_education: Mapped[bool | None] = mapped_column(Boolean)
    professionalitet: Mapped[bool | None] = mapped_column(Boolean)
    in_demand: Mapped[bool | None] = mapped_column(Boolean)
    accreditation: Mapped[bool | None] = mapped_column(Boolean)
    has_measure: Mapped[bool | None] = mapped_column(Boolean)
    specialty_uuid: Mapped[str | None] = mapped_column(Text)


class Subject(Base):
    __tablename__ = "subjects"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True)


class Qualification(Base):
    __tablename__ = "qualifications"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True)


program_subjects = Table(
    "program_subjects",
    Base.metadata,
    Column(
        "program_id",
        Text,
        ForeignKey(f"{SPO_DB_SCHEMA}.programs.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("subject_id", BigInteger, ForeignKey(f"{SPO_DB_SCHEMA}.subjects.id"), primary_key=True),
)

program_qualifications = Table(
    "program_qualifications",
    Base.metadata,
    Column(
        "program_id",
        Text,
        ForeignKey(f"{SPO_DB_SCHEMA}.programs.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "qualification_id",
        BigInteger,
        ForeignKey(f"{SPO_DB_SCHEMA}.qualifications.id"),
        primary_key=True,
    ),
)
