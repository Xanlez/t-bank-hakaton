"""Short post-onboarding interview and catalogue recommendations."""

import json
from typing import Annotated, Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.exc import SQLAlchemyError

from ..config import ONBOARDING_COOKIE_NAME
from ..db.models import UserOnboarding
from ..db.session import DatabaseSession
from ..services.assistant import ChatUnavailable, ask_hades_chat
from ..services.onboarding import find_draft, require_draft, saved_answers
from ..services.recommendations import find_internships, find_programs
from .dependencies import SessionAccount, write_dependencies


router = APIRouter(prefix="/api/interview", dependencies=write_dependencies)
Answer = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


class Interview(BaseModel):
    onboarding_id: UUID | None = None
    kind: Literal["university", "internship"]
    focus: Answer


class CompletedInterview(Interview):
    detail: Answer
    preference: Literal["any", "budget", "remote"] = "any"


def profile_for(interview, request, account, db):
    if interview.onboarding_id:
        draft = find_draft(db, request.cookies.get(ONBOARDING_COOKIE_NAME))
        return require_draft(draft, interview.onboarding_id).answers
    if account:
        saved = db.get(UserOnboarding, account.id)
        if saved and isinstance(saved.answers, dict):
            return saved.answers
        answers = saved_answers(db, account.id)
        if answers:
            return answers
    raise HTTPException(410, "Открой анкету заново, чтобы продолжить интервью.")


@router.post("/question")
def follow_up(interview: Interview, request: Request, account: SessionAccount, db: DatabaseSession):
    profile = profile_for(interview, request, account, db)
    subject = "программу вуза" if interview.kind == "university" else "стажировку"
    fallback = (
        "Какой предмет или технологию ты хочешь изучать глубже?"
        if interview.kind == "university" else "С какой технологией или задачей ты хочешь работать на стажировке?"
    )
    keys = ("education", "direction", "directions", "goals", "preparation", "city", "city_name")
    context = {key: profile.get(key) for key in keys if profile.get(key) is not None}
    prompt = (
        f"Ты проводишь короткое интервью, чтобы подобрать {subject}. "
        "Спроси про один конкретный предмет, технологию или задачу в рамках интереса собеседника. "
        "Учитывай его опыт. Верни только один короткий вопрос на «ты», без введения, списка и рекомендаций. "
        "Не переспрашивай город, цель и направление.\n"
        f"Анкета: {json.dumps(context, ensure_ascii=False)}\nИнтерес собеседника: {interview.focus}"
    )
    try:
        question = ask_hades_chat(prompt)
        if question.endswith("?") and question.count("?") == 1 and len(question) <= 250:
            return {"question": question}
    except ChatUnavailable:
        pass
    return {"question": fallback}


@router.post("/recommendations")
def recommendations(interview: CompletedInterview, request: Request, account: SessionAccount, db: DatabaseSession):
    profile = profile_for(interview, request, account, db)
    university = interview.kind == "university"
    if (university and interview.preference == "remote") or (not university and interview.preference == "budget"):
        raise HTTPException(422, "Проверь условие подбора.")
    search = find_programs if university else find_internships
    city = profile.get("city_name") or profile.get("city") or ""
    relocation = profile["relocation"] if "relocation" in profile else bool(profile.get("restrictions", {}).get("relocation"))
    try:
        items = search(interview.focus, interview.detail, city, relocation, interview.preference)
    except (RuntimeError, psycopg.Error, SQLAlchemyError) as error:
        raise HTTPException(503, "Каталог временно недоступен. Попробуй ещё раз.") from error
    return {"items": items}
