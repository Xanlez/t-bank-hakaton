from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, ForeignKey, Identity, Index, LargeBinary, SmallInteger, Text, UniqueConstraint,
    func, text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    email: Mapped[str] = mapped_column(Text, unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    onboarding: Mapped["UserOnboarding | None"] = relationship()


class LoginSession(Base):
    __tablename__ = "sessions"
    __table_args__ = (Index("sessions_expires_at", "expires_at"),)

    token_hash: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id", ondelete="CASCADE"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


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
    answers: Mapped[dict] = mapped_column(JSONB)
    route_plan: Mapped[dict] = mapped_column(JSONB)
    consent_version: Mapped[str] = mapped_column(Text)
    consent_recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AuthAttempt(Base):
    __tablename__ = "auth_attempts"
    __table_args__ = (Index("auth_attempts_window_start", "window_start"),)

    bucket: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    window_start: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    attempts: Mapped[int]


# Typed onboarding and profile tables. Codes of cities, specialties, directions, skills and exam subjects
# come from shared/*.json and are validated by the API, so those lists change without a migration.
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


class ProfileDetails(Base):
    __tablename__ = "profile_details"
    __table_args__ = (
        CheckConstraint("char_length(display_name) BETWEEN 1 AND 40", name="profile_details_display_name"),
        CheckConstraint(
            "cardinality(target_institutions) <= 5 AND array_position(target_institutions, NULL) IS NULL",
            name="profile_details_target_institutions",
        ),
        CheckConstraint("array_position(programming_languages, NULL) IS NULL", name="profile_details_languages"),
        CheckConstraint("jsonb_typeof(direction_skills) = 'object'", name="profile_details_direction_skills"),
    )

    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    display_name: Mapped[str | None] = mapped_column(Text)
    school_profile: Mapped[str | None] = mapped_column(Text)
    target_institutions: Mapped[list[str]] = mapped_column(TextList, server_default=text("'{}'"))
    programming_languages: Mapped[list[str]] = mapped_column(TextList, server_default=text("'{}'"))
    link_github: Mapped[str | None] = mapped_column(Text)
    link_codeforces: Mapped[str | None] = mapped_column(Text)
    link_stepik: Mapped[str | None] = mapped_column(Text)
    link_portfolio: Mapped[str | None] = mapped_column(Text)
    # Self-assessment (0-2) of the skills of chosen directions, by skill code. It feeds skill_nodes as source "self".
    direction_skills: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Exam(Base):
    """A passed exam. Mock exams and plans are not stored."""

    __tablename__ = "exams"
    __table_args__ = (
        UniqueConstraint("account_id", "exam_type", "subject", name="exams_account_exam"),
        CheckConstraint("exam_type IN ('oge', 'ege')", name="exams_exam_type"),
        CheckConstraint("score BETWEEN 0 AND 100", name="exams_score"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id", ondelete="CASCADE"))
    exam_type: Mapped[str] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(Text)
    score: Mapped[int] = mapped_column(SmallInteger)


class Achievement(Base):
    __tablename__ = "achievements"
    __table_args__ = (
        Index("achievements_account_id", "account_id"),
        CheckConstraint("type IN ('olympiad', 'course', 'certificate', 'hackathon', 'other')", name="achievements_type"),
        CheckConstraint("char_length(title) BETWEEN 2 AND 120", name="achievements_title"),
        CheckConstraint("year BETWEEN 2010 AND 2100", name="achievements_year"),
        CheckConstraint(
            "level IN ('school', 'municipal', 'regional', 'national', 'international')", name="achievements_level",
        ),
        CheckConstraint("award IN ('participant', 'prize', 'winner')", name="achievements_award"),
        CheckConstraint(
            "type IN ('olympiad', 'hackathon') OR (level IS NULL AND award IS NULL)", name="achievements_level_scope",
        ),
        CheckConstraint("cardinality(skills) <= 3 AND array_position(skills, NULL) IS NULL", name="achievements_skills"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id", ondelete="CASCADE"))
    type: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    year: Mapped[int | None] = mapped_column(SmallInteger)
    result: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    level: Mapped[str | None] = mapped_column(Text)
    award: Mapped[str | None] = mapped_column(Text)
    # Skill graph nodes this achievement confirms, chosen by the person.
    skills: Mapped[list[str]] = mapped_column(TextList, server_default=text("'{}'"))


class SkillNode(Base):
    """A skill graph node computed by the server. Confidence is a label, not a probability."""

    __tablename__ = "skill_nodes"
    __table_args__ = (
        CheckConstraint("level BETWEEN 0 AND 3", name="skill_nodes_level"),
        CheckConstraint("confidence IN ('low', 'medium', 'high')", name="skill_nodes_confidence"),
        CheckConstraint(
            "cardinality(sources) > 0 AND sources <@ ARRAY['self', 'achievement', 'test']"
            " AND array_position(sources, NULL) IS NULL",
            name="skill_nodes_sources",
        ),
        CheckConstraint("level < 3 OR sources && ARRAY['achievement', 'test']", name="skill_nodes_confirmed_level"),
    )

    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    skill: Mapped[str] = mapped_column(Text, primary_key=True)
    level: Mapped[int] = mapped_column(SmallInteger)
    confidence: Mapped[str] = mapped_column(Text)
    sources: Mapped[list[str]] = mapped_column(TextList)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SkillTestResult(Base):
    """A micro-test result written by the system. The question bank is not part of this schema."""

    __tablename__ = "test_results"
    __table_args__ = (
        Index("test_results_account_id", "account_id"),
        CheckConstraint("level BETWEEN 0 AND 3", name="test_results_level"),
        CheckConstraint("score >= 0", name="test_results_score"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id", ondelete="CASCADE"))
    skill: Mapped[str] = mapped_column(Text)
    level: Mapped[int] = mapped_column(SmallInteger)
    score: Mapped[int] = mapped_column(SmallInteger)
    passed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
