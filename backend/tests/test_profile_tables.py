"""Table constraints of the onboarding and profile schema. Needs PostgreSQL: set TEST_DATABASE_URL to an empty database."""

import os

import pytest
from sqlalchemy import insert, inspect
from sqlalchemy.exc import IntegrityError

from backend.db.models import Account, Achievement, Exam, Onboarding, ProfileDetails, SkillNode, SkillTestResult
from backend.db.session import create_database_engine, prepare_database

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL is not set")

ANSWERS = {
    "education": "school_10", "city_code": "16-kazan", "city_name": "Казань", "format": "any", "relocation": False,
    "paid_ok": False, "weekly_time": "3-5", "goals": ["admission_university", "practice"], "deadline": "school_year",
    "directions": ["backend", "data_science"], "skill_math": 2, "skill_algorithms": 1, "skill_programming": 1,
    "skill_english": 0, "exams_passed": False, "age_group": "under_18", "consent_processing": True,
    "consent_parent": True, "consent_version": "test",
}


@pytest.fixture(scope="module")
def engine():
    engine = create_database_engine(DATABASE_URL)
    prepare_database(engine)
    prepare_database(engine)  # Startup runs on every deploy and must be repeatable.
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine):
    with engine.connect() as connection:
        transaction = connection.begin()
        account_id = connection.execute(
            insert(Account).values(email="tables@example.ru", password_hash="x").returning(Account.id)
        ).scalar_one()
        yield connection, account_id
        transaction.rollback()


def rejected(connection, model, **values):
    with pytest.raises(IntegrityError), connection.begin_nested():
        connection.execute(insert(model).values(**values))


def test_tables_exist(engine):
    assert {"onboarding", "profile_details", "exams", "achievements", "skill_nodes", "test_results"} <= set(
        inspect(engine).get_table_names()
    )


def test_onboarding_accepts_valid_answers(db):
    connection, account_id = db
    connection.execute(insert(Onboarding).values(account_id=account_id, **ANSWERS))
    undecided = {**ANSWERS, "goals": [], "deadline": None, "directions": []}
    spo = {**ANSWERS, "education": "spo_2", "spo_specialty_code": "09.02.07", "goals": ["job"], "age_group": "adult",
           "consent_parent": False}
    # Skills and exams are filled later in the profile.
    short = {name: value for name, value in ANSWERS.items() if not name.startswith("skill_") and name != "exams_passed"}
    for answers in (undecided, spo, short):
        with connection.begin_nested() as savepoint:
            connection.execute(Onboarding.__table__.delete().where(Onboarding.account_id == account_id))
            connection.execute(insert(Onboarding).values(account_id=account_id, **answers))
            savepoint.rollback()


@pytest.mark.parametrize("changes", [
    {"education": "school_4"},
    {"education": "school_12"},
    {"education": "spo_2"},
    {"spo_specialty_code": "09.02.07"},
    {"format": "hybrid"},
    {"weekly_time": "1-2"},
    {"goals": ["admission_college", "admission_university"]},
    {"goals": ["practice", "job"]},
    {"goals": ["job", "job"]},
    {"goals": ["competition"]},
    {"goals": ["admission_university", "job", "practice"]},
    {"education": "spo_2", "spo_specialty_code": "09.02.07", "goals": ["admission_college"]},
    {"goals": [], "deadline": "summer"},
    {"deadline": None},
    {"deadline": "2027-06-01"},
    {"directions": ["a", "b", "c", "d", "e", "f"]},
    {"skill_math": 3},
    {"skill_english": -1},
    {"age_group": "minor"},
    {"consent_processing": False},
    {"consent_parent": False},
])
def test_onboarding_rejects(db, changes):
    connection, account_id = db
    rejected(connection, Onboarding, account_id=account_id, **{**ANSWERS, **changes})


def test_profile_details(db):
    connection, account_id = db
    connection.execute(insert(ProfileDetails).values(account_id=account_id))
    row = connection.execute(ProfileDetails.__table__.select().where(ProfileDetails.account_id == account_id)).one()
    assert (row.target_institutions, row.programming_languages, row.direction_skills) == ([], [], {})
    connection.execute(ProfileDetails.__table__.delete().where(ProfileDetails.account_id == account_id))
    rejected(connection, ProfileDetails, account_id=account_id, display_name="")
    rejected(connection, ProfileDetails, account_id=account_id, display_name="я" * 41)
    rejected(connection, ProfileDetails, account_id=account_id, target_institutions=["вуз"] * 6)
    rejected(connection, ProfileDetails, account_id=account_id, direction_skills=[1])


def test_exams(db):
    connection, account_id = db
    exam = {"account_id": account_id, "exam_type": "ege", "subject": "informatics", "score": 88}
    connection.execute(insert(Exam).values(**exam))
    rejected(connection, Exam, **exam)
    rejected(connection, Exam, **{**exam, "exam_type": "mock"})
    rejected(connection, Exam, **{**exam, "subject": "physics", "score": 101})


def test_achievements(db):
    connection, account_id = db
    olympiad = {"account_id": account_id, "type": "olympiad", "title": "Олимпиада по информатике", "year": 2026,
                "level": "regional", "award": "prize", "skills": ["algorithms", "programming"]}
    connection.execute(insert(Achievement).values(**olympiad))
    connection.execute(insert(Achievement).values(account_id=account_id, type="course", title="Курс по Python"))
    rejected(connection, Achievement, **{**olympiad, "type": "project"})
    rejected(connection, Achievement, **{**olympiad, "type": "course"})
    rejected(connection, Achievement, **{**olympiad, "level": "city"})
    rejected(connection, Achievement, **{**olympiad, "award": "gold"})
    rejected(connection, Achievement, **{**olympiad, "skills": ["a", "b", "c", "d"]})
    rejected(connection, Achievement, **{**olympiad, "title": "О"})


def test_skill_nodes_and_test_results(db):
    connection, account_id = db
    node = {"account_id": account_id, "skill": "programming", "level": 2, "confidence": "low", "sources": ["self"]}
    connection.execute(insert(SkillNode).values(**node))
    connection.execute(insert(SkillNode).values(
        **{**node, "skill": "algorithms", "level": 3, "confidence": "high", "sources": ["self", "achievement"]}
    ))
    rejected(connection, SkillNode, **node)
    rejected(connection, SkillNode, **{**node, "skill": "math", "level": 3})
    rejected(connection, SkillNode, **{**node, "skill": "math", "confidence": "0.7"})
    rejected(connection, SkillNode, **{**node, "skill": "math", "sources": []})
    rejected(connection, SkillNode, **{**node, "skill": "math", "sources": ["exam"]})
    connection.execute(insert(SkillTestResult).values(account_id=account_id, skill="programming", level=2, score=4))
    rejected(connection, SkillTestResult, account_id=account_id, skill="programming", level=4, score=4)


def test_rows_are_removed_with_the_account(db):
    connection, account_id = db
    connection.execute(insert(Onboarding).values(account_id=account_id, **ANSWERS))
    connection.execute(insert(Exam).values(account_id=account_id, exam_type="oge", subject="math", score=20))
    connection.execute(Account.__table__.delete().where(Account.id == account_id))
    for model in (Onboarding, Exam):
        assert connection.execute(model.__table__.select().where(model.account_id == account_id)).first() is None
