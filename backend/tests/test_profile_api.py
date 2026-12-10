"""Questionnaire and profile API against PostgreSQL: set TEST_DATABASE_URL to an empty database."""

import os
from uuid import uuid4

import pytest

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE_URL, reason="TEST_DATABASE_URL is not set")
os.environ["SESSION_COOKIE_SECURE"] = "false"
if DATABASE_URL:
    os.environ["DATABASE_URL"] = DATABASE_URL

from fastapi.testclient import TestClient  # noqa: E402

from backend.main import app  # noqa: E402

HEADERS = {"X-Marshrut-Request": "1"}
ANSWERS = {
    "education": "school_10", "city_code": "16-kazan", "format": "any", "relocation": False, "paid_ok": False,
    "weekly_time": "3-5", "goals": ["admission_university", "practice"], "deadline": "school_year",
    "directions": ["backend", "data_science"],
    "age_group": "under_18", "consent_processing": True, "consent_parent": True,
}
# Accounts stay in the database, so every run registers new addresses.
emails = iter(f"student-{uuid4().hex}@example.ru" for _ in range(1000))


@pytest.fixture(scope="module")
def server():
    with TestClient(app, headers=HEADERS):
        yield


@pytest.fixture
def client(server):
    return TestClient(app, headers=HEADERS)


def register(client, answers=ANSWERS):
    """Pass the questionnaire as a guest, then keep the plan in a new account."""
    result = client.post("/api/routes", json=answers)
    assert result.status_code == 200, result.text
    plan = result.json()
    selection = {"onboarding_id": plan["onboarding_id"], "progress_by_route": {plan["routes"][0]["id"]: [0]}}
    account = client.post("/api/register", json={
        "email": next(emails), "password": "long-enough-password", "onboarding": selection,
    })
    assert account.status_code == 201, account.text
    return account.json()["account"]


@pytest.mark.parametrize("changes", [
    {"goals": ["admission_college", "admission_university"]},
    {"goals": ["practice", "job"]},
    {"goals": ["competition"]},
    {"goals": [], "deadline": "summer"},
    {"deadline": None},
    {"weekly_time": "1-2"},
    {"city_code": "unknown"},
    {"city_code": "other"},
    {"education": "spo_2"},
    {"education": "spo_2", "spo_specialty_code": "09.02.07", "goals": ["admission_college"]},
    {"spo_specialty_code": "09.02.07"},
    {"directions": ["backend", "backend"]},
    {"directions": ["cooking"]},
    {"skill_math": 2},
    {"exams": []},
    {"consent_parent": False},
    {"budget": 0},
])
def test_questionnaire_rejects(client, changes):
    assert client.post("/api/routes", json={**ANSWERS, **changes}).status_code == 422


def test_answers_are_saved_with_the_account(client):
    account = register(client)
    assert account["answers"] == {**ANSWERS, "spo_specialty_code": None, "city_name": "Казань"}
    assert list(account["plan"]["progress_by_route"].values()) == [[0]]
    assert client.get("/api/session").json()["account"] == account

    profile = client.get("/api/profile").json()["profile"]
    assert profile["answers"] == account["answers"]
    # Skills and exams are not part of the short questionnaire.
    assert profile["exams"] == [] and profile["skill_nodes"] == []
    assert set(profile["base_skills"].values()) == {None}
    assert profile["details"]["display_name"] is None and profile["achievements"] == []


def test_undecided_student_and_other_city(client):
    answers = {
        **ANSWERS, "education": "spo_2", "spo_specialty_code": "09.02.07", "city_code": "other", "city_name": " Кукмор ",
        "goals": [], "deadline": None, "directions": [],
        "age_group": "adult", "consent_parent": False,
    }
    saved = register(client, answers)["answers"]
    assert (saved["city_name"], saved["goals"], saved["directions"]) == ("Кукмор", [], [])


def test_profile_requires_account(client):
    assert client.get("/api/profile").status_code == 401
    assert client.put("/api/profile/details", json={}).status_code == 401


def test_profile_update_and_skill_graph(client):
    register(client)
    update = {
        "display_name": " Женя ", "school_profile": "physmath", "target_institutions": ["ИТМО", "КФУ"],
        "programming_languages": ["python", "cpp"], "link_github": "https://github.com/student",
        "skill_math": 2, "skill_algorithms": 1, "skill_programming": 1, "skill_english": 0,
        "direction_skills": {"server_databases": 1, "machine_learning": 2, "web_markup": 2},
        "achievements": [
            {"type": "olympiad", "title": "Олимпиада по информатике", "year": 2026, "level": "regional",
             "award": "prize", "skills": ["algorithms", "programming"]},
            {"type": "course", "title": "Курс по SQL", "url": "https://stepik.org/cert/1", "skills": ["data_analysis"]},
            {"type": "course", "title": "Курс по математике", "skills": ["math"]},
        ],
        "exams": [{"exam_type": "oge", "subject": "informatics", "score": 18}],
    }
    response = client.put("/api/profile/details", json=update)
    assert response.status_code == 200, response.text
    profile = response.json()["profile"]
    assert profile == client.get("/api/profile").json()["profile"]
    assert profile["details"]["display_name"] == "Женя"
    assert profile["details"]["link_github"] == "https://github.com/student"
    assert [item["title"] for item in profile["achievements"]] == [item["title"] for item in update["achievements"]]
    assert profile["exams"] == update["exams"]
    assert profile["base_skills"] == {"skill_math": 2, "skill_algorithms": 1, "skill_programming": 1, "skill_english": 0}

    nodes = {node["skill"]: (node["level"], node["confidence"], node["sources"]) for node in profile["skill_nodes"]}
    assert nodes["algorithms"] == (3, "high", ["achievement", "self"])
    assert nodes["data_analysis"] == (2, "medium", ["achievement"])
    assert nodes["math"] == (2, "low", ["achievement", "self"])
    assert nodes["server_databases"] == (1, "low", ["self"])
    assert nodes["machine_learning"] == (2, "low", ["self"])
    assert nodes["english"] == (0, "low", ["self"])
    assert "web_markup" not in nodes  # The frontend direction is not chosen.

    # Passing the questionnaire again keeps what was filled in the profile.
    plan = client.post("/api/routes", json={**ANSWERS, "goals": ["job"]}).json()
    assert client.put("/api/profile", json={"onboarding_id": plan["onboarding_id"], "progress_by_route": {}}).status_code == 200
    again = client.get("/api/profile").json()["profile"]
    assert again["answers"]["goals"] == ["job"]
    assert (again["base_skills"], again["exams"], again["skill_nodes"]) == (profile["base_skills"], profile["exams"], profile["skill_nodes"])

    assert client.put("/api/profile/details", json={}).json()["profile"]["achievements"] == []


@pytest.mark.parametrize("update", [
    {"full_name": "Иванов Иван"},
    {"birth_date": "2010-01-01"},
    {"health": "ОВЗ"},
    {"display_name": "я" * 41},
    {"school_profile": "sport"},
    {"target_institutions": ["вуз"] * 6},
    {"programming_languages": ["python", "python"]},
    {"link_github": "https://example.com/student"},
    {"link_portfolio": "http://example.com"},
    {"direction_skills": {"math": 2}},
    {"skill_math": 3},
    {"exams": [{"exam_type": "ege", "subject": "math", "score": 70}]},
    {"exams": [{"exam_type": "oge", "subject": "informatics", "score": 18}] * 2},
    {"direction_skills": {"web_markup": 3}},
    {"achievements": [{"type": "project", "title": "Бот"}]},
    {"achievements": [{"type": "course", "title": "Курс", "award": "winner"}]},
    {"achievements": [{"type": "olympiad", "title": "Олимпиада", "skills": ["a", "b"]}]},
    {"exams": [{"exam_type": "ege", "subject": "informatics", "score": 101}]},
])
def test_profile_rejects(client, update):
    register(client)
    assert client.put("/api/profile/details", json=update).status_code == 422


def test_validation_errors_hide_submitted_values(client):
    register(client)
    response = client.put("/api/profile/details", json={"link_github": "https://example.com/secret"})
    assert "secret" not in response.text and "GitHub" in response.json()["detail"][0]["msg"]


def test_retaking_the_questionnaire_replaces_answers(client):
    register(client)
    plan = client.post("/api/routes", json={**ANSWERS, "goals": ["job"]}).json()
    saved = client.put("/api/profile", json={"onboarding_id": plan["onboarding_id"], "progress_by_route": {}})
    assert saved.status_code == 200, saved.text
    assert saved.json()["account"]["answers"]["goals"] == ["job"]
