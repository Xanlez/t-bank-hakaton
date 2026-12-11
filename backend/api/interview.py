"""Short post-onboarding dynamic AI interview and catalogue recommendations."""

from typing import Annotated, Literal
from uuid import UUID

import psycopg
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints, ValidationError
from sqlalchemy.exc import SQLAlchemyError

from ..config import ONBOARDING_COOKIE_NAME
from ..db.models import UserOnboarding
from ..db.session import DatabaseSession
from ..schemas.routes import GenerationResult, RouteSource
from ..services.assistant import ChatUnavailable
from ..services.interview_agent import analyze_interview, generate_model_routes, generate_next_question
from ..services.onboarding import find_draft, require_draft, saved_answers
from ..services.recommendations import find_internships, find_programs
from .dependencies import SessionAccount, write_dependencies


router = APIRouter(prefix="/api/interview", dependencies=write_dependencies)
Answer = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


class InterviewTurn(BaseModel):
    question: Answer
    answer: Answer


class Interview(BaseModel):
    onboarding_id: UUID | None = None
    kind: Literal["university", "internship", "both"]
    focus: Answer
    strengths: list[str] = Field(default_factory=list, max_length=8)
    history: list[InterviewTurn] = Field(default_factory=list, max_length=5)


class CompletedInterview(Interview):
    detail: Answer
    preference: Literal["any", "budget", "remote"] = "any"
    university_preference: Literal["any", "budget"] = "any"
    internship_preference: Literal["any", "remote"] = "any"


class SummaryRequest(CompletedInterview):
    strengths: list[str] = Field(default_factory=list, max_length=8)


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
    history = [{"question": turn.question, "answer": turn.answer} for turn in interview.history]
    try:
        return generate_next_question(
            kind=interview.kind,
            focus=interview.focus,
            strengths=interview.strengths,
            profile=profile,
            history=history,
        )
    except ChatUnavailable as error:
        raise HTTPException(503, str(error)) from error


@router.post("/recommendations")
def recommendations(interview: CompletedInterview, request: Request, account: SessionAccount, db: DatabaseSession):
    profile = profile_for(interview, request, account, db)
    city = profile.get("city_name") or profile.get("city") or ""
    relocation = profile["relocation"] if "relocation" in profile else bool(profile.get("restrictions", {}).get("relocation"))

    if interview.kind == "both":
        uni_err = intern_err = None
        universities, internships = [], []
        try:
            universities = find_programs(
                interview.focus, interview.detail, city, relocation, interview.university_preference,
            )
        except (RuntimeError, psycopg.Error, SQLAlchemyError) as error:
            uni_err = error
        try:
            internships = find_internships(
                interview.focus, interview.detail, city, relocation, interview.internship_preference,
            )
        except (RuntimeError, psycopg.Error, SQLAlchemyError) as error:
            intern_err = error
        if uni_err and intern_err:
            raise HTTPException(503, "Каталог временно недоступен. Попробуй ещё раз.") from uni_err
        return {"items": [*universities, *internships], "universities": universities, "internships": internships}

    university = interview.kind == "university"
    if (university and interview.preference == "remote") or (not university and interview.preference == "budget"):
        raise HTTPException(422, "Проверь условие подбора.")
    search = find_programs if university else find_internships
    try:
        items = search(interview.focus, interview.detail, city, relocation, interview.preference)
    except (RuntimeError, psycopg.Error, SQLAlchemyError) as error:
        raise HTTPException(503, "Каталог временно недоступен. Попробуй ещё раз.") from error
    return {"items": items}


def _valid_sources(records: list, existing: list[dict], *, is_university: bool) -> list[dict]:
    sources: list[dict] = []
    seen_urls: set[str] = set()
    for item in records:
        url = str(item.get("url") or "").strip()
        if not url or url in seen_urls:
            continue
        org = str(item.get("organization") or "").strip()
        title_raw = str(item.get("title") or "").strip()
        label = f"{org} — {title_raw}" if (is_university and org and title_raw) else (f"{title_raw} ({org})" if org and title_raw else (title_raw or org))
        label = label[:120].strip()
        if not label:
            continue
        try:
            validated = RouteSource(title=label, url=url).model_dump(mode="json")
        except ValidationError:
            continue
        seen_urls.add(url)
        sources.append(validated)
        if len(sources) >= 4:
            break
    for src in existing:
        url = str(src.get("url") or "")
        if url and url not in seen_urls and len(sources) < 5:
            sources.append(src)
            seen_urls.add(url)
    return sources or existing


def _enrich_saved_routes(
    interview: SummaryRequest,
    profile: dict,
    history: list[dict[str, str]] | None,
    request: Request,
    account,
    db,
) -> list[dict] | None:
    holder = None
    if interview.onboarding_id:
        draft = find_draft(db, request.cookies.get(ONBOARDING_COOKIE_NAME), lock=True)
        if draft is not None and getattr(draft, "id", None) == interview.onboarding_id:
            holder = draft
    elif account:
        holder = db.get(UserOnboarding, account.id)
    if holder is None or not isinstance(getattr(holder, "route_plan", None), dict):
        return None
    raw_routes = holder.route_plan.get("routes")
    if not isinstance(raw_routes, list) or len(raw_routes) < 2:
        return None

    city = profile.get("city_name") or profile.get("city") or ""
    relocation = profile["relocation"] if "relocation" in profile else bool(profile.get("restrictions", {}).get("relocation"))
    uni_pref = interview.university_preference if interview.kind == "both" else (interview.preference if interview.kind == "university" else "any")
    intern_pref = interview.internship_preference if interview.kind == "both" else (interview.preference if interview.kind == "internship" else "any")

    unis, interns = [], []
    try:
        unis = find_programs(interview.focus, interview.detail, city, relocation, uni_pref)
    except Exception:
        unis = []
    try:
        interns = find_internships(interview.focus, interview.detail, city, relocation, intern_pref)
    except Exception:
        interns = []

    model_routes = generate_model_routes(
        kind=interview.kind,
        focus=interview.focus,
        detail=interview.detail,
        strengths=interview.strengths,
        profile=profile,
        history=history,
        base_routes=raw_routes,
        universities=unis,
        internships=interns,
    )

    preferred_ids = (
        ["admission", "practice", "hybrid"] if interview.kind in {"both", "university"}
        else ["practice", "admission", "hybrid"]
    )
    candidate_routes = model_routes if model_routes else [dict(r) for r in raw_routes]

    updated: list[dict] = []
    for route in candidate_routes:
        copy = dict(route)
        rid = copy.get("id")
        if rid == "admission" and unis:
            copy["sources"] = _valid_sources(unis, list(copy.get("sources") or []), is_university=True)
        elif rid == "practice" and interns:
            copy["sources"] = _valid_sources(interns, list(copy.get("sources") or []), is_university=False)
        elif rid == "hybrid" and (unis or interns):
            mixed = [
                *_valid_sources(unis[:2], [], is_university=True),
                *_valid_sources(interns[:2], [], is_university=False),
            ]
            if mixed:
                copy["sources"] = mixed[:5]
        updated.append(copy)

    if not model_routes:
        updated.sort(key=lambda r: (preferred_ids.index(r["id"]) if r.get("id") in preferred_ids else len(preferred_ids)))

    try:
        validated = GenerationResult(routes=updated).model_dump(mode="json")["routes"]
    except ValidationError:
        return None

    # Keep only valid route IDs in progress_by_route so SavedPlan remains consistent
    valid_ids = {r["id"] for r in validated}
    prev_progress = holder.route_plan.get("progress_by_route")
    clean_progress = (
        {k: [] for k in prev_progress if k in valid_ids}
        if isinstance(prev_progress, dict)
        else {}
    )
    if len(clean_progress) > 1:
        first_key = next(iter(clean_progress))
        clean_progress = {first_key: []}

    holder.route_plan = {**holder.route_plan, "routes": validated, "progress_by_route": clean_progress}
    db.commit()
    return validated


@router.post("/complete")
def complete_interview(interview: SummaryRequest, request: Request, account: SessionAccount, db: DatabaseSession):
    profile = profile_for(interview, request, account, db)
    history = [{"question": turn.question, "answer": turn.answer} for turn in interview.history]
    routes = _enrich_saved_routes(interview, profile, history or None, request, account, db)
    return {"routes": routes}


@router.post("/summary")
def interview_summary(interview: SummaryRequest, request: Request, account: SessionAccount, db: DatabaseSession):
    profile = profile_for(interview, request, account, db)
    history = [{"question": turn.question, "answer": turn.answer} for turn in interview.history]
    analysis = analyze_interview(
        kind=interview.kind,
        focus=interview.focus,
        detail=interview.detail,
        strengths=interview.strengths,
        profile=profile,
        history=history or None,
    )
    routes = _enrich_saved_routes(interview, profile, history or None, request, account, db)
    if routes is not None:
        return {**analysis, "routes": routes}
    return analysis
