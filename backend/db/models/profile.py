from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Identity, Index, SmallInteger, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base
from .onboarding import TextList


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
