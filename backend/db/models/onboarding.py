from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, LargeBinary, SmallInteger, Text, func, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class UserOnboarding(Base):
    __tablename__ = "user_onboardings"

    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    # Answers saved before the typed onboarding table existed. New answers go to Onboarding and Exam.
    answers: Mapped[dict | None] = mapped_column(JSONB)
    route_plan: Mapped[dict | None] = mapped_column(JSONB)
    consent_version: Mapped[str | None] = mapped_column(Text)
    consent_recorded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TemporaryOnboarding(Base):
    __tablename__ = "temporary_onboardings"
    __table_args__ = (Index("temporary_onboardings_expires_at", "expires_at"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    # Answers saved before the typed onboarding table existed. New answers go to Onboarding and Exam.
    answers: Mapped[dict | None] = mapped_column(JSONB)
    route_plan: Mapped[dict] = mapped_column(JSONB)
    consent_version: Mapped[str] = mapped_column(Text)
    consent_recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


TextList = ARRAY(Text, dimensions=1)


class Onboarding(Base):
    __tablename__ = "onboarding"
    __table_args__ = (
        CheckConstraint(r"education ~ '^(school_([5-9]|10|11)|spo_[1-5])$'", name="onboarding_education"),
        CheckConstraint("(education LIKE 'spo%') = (spo_specialty_code IS NOT NULL)", name="onboarding_spo_specialty"),
        CheckConstraint("format IN ('online', 'offline', 'any')", name="onboarding_format"),
        CheckConstraint("weekly_time IN ('0-2', '3-5', '6-10', '10+')", name="onboarding_weekly_time"),
        CheckConstraint(
            """
            goals <@ ARRAY['admission_college', 'admission_university', 'practice', 'job']
            AND array_position(goals, NULL) IS NULL
            AND cardinality(goals) <= 2
            AND NOT goals @> ARRAY['admission_college', 'admission_university']
            AND NOT goals @> ARRAY['practice', 'job']
            AND (cardinality(goals) < 2 OR goals[1] <> goals[2])
            """,
            name="onboarding_goals",
        ),
        CheckConstraint("NOT (education LIKE 'spo%' AND goals @> ARRAY['admission_college'])", name="onboarding_spo_goals"),
        CheckConstraint("deadline IN ('summer', 'school_year', '1-2_years', 'none')", name="onboarding_deadline"),
        CheckConstraint("(cardinality(goals) > 0) = (deadline IS NOT NULL)", name="onboarding_deadline_asked"),
        CheckConstraint("cardinality(directions) <= 5 AND array_position(directions, NULL) IS NULL", name="onboarding_directions"),
        CheckConstraint(
            "skill_math BETWEEN 0 AND 2 AND skill_algorithms BETWEEN 0 AND 2"
            " AND skill_programming BETWEEN 0 AND 2 AND skill_english BETWEEN 0 AND 2",
            name="onboarding_skills",
        ),
        CheckConstraint("age_group IN ('under_18', 'adult')", name="onboarding_age_group"),
        CheckConstraint("consent_processing", name="onboarding_consent_processing"),
        CheckConstraint("age_group <> 'under_18' OR consent_parent", name="onboarding_consent_parent"),
    )

    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    education: Mapped[str] = mapped_column(Text)
    spo_specialty_code: Mapped[str | None] = mapped_column(Text)
    city_code: Mapped[str] = mapped_column(Text)
    city_name: Mapped[str] = mapped_column(Text)
    format: Mapped[str] = mapped_column(Text)
    relocation: Mapped[bool]
    paid_ok: Mapped[bool]
    weekly_time: Mapped[str] = mapped_column(Text)
    # An empty list of goals or directions means "not decided yet".
    goals: Mapped[list[str]] = mapped_column(TextList)
    deadline: Mapped[str | None] = mapped_column(Text)
    directions: Mapped[list[str]] = mapped_column(TextList)
    # Skills and exams are filled in the profile after the short questionnaire; NULL means "not answered yet".
    skill_math: Mapped[int | None] = mapped_column(SmallInteger)
    skill_algorithms: Mapped[int | None] = mapped_column(SmallInteger)
    skill_programming: Mapped[int | None] = mapped_column(SmallInteger)
    skill_english: Mapped[int | None] = mapped_column(SmallInteger)
    # Follows the list of exams each time the profile is saved.
    exams_passed: Mapped[bool | None]
    age_group: Mapped[str] = mapped_column(Text)
    consent_processing: Mapped[bool]
    consent_parent: Mapped[bool] = mapped_column(server_default=text("false"))
    consent_version: Mapped[str] = mapped_column(Text)
    consent_recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
