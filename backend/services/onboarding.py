from datetime import timedelta
from hashlib import sha256
from secrets import token_urlsafe
from uuid import UUID

from fastapi import HTTPException, Response
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import CONSENT_VERSION, ONBOARDING_COOKIE_NAME, ONBOARDING_SECONDS, SECURE_COOKIE
from ..db.crud import onboarding as records
from ..db.models.onboarding import TemporaryOnboarding, UserOnboarding
from ..schemas.routes import GenerationResult, OnboardingSelection, Questionnaire, SavedPlan


def token_digest(token: str | None) -> bytes | None:
    if token and len(token) == 43:
        return sha256(token.encode()).digest()
    return None


def set_onboarding_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        ONBOARDING_COOKIE_NAME, token, max_age=ONBOARDING_SECONDS, httponly=True,
        secure=SECURE_COOKIE, samesite="lax", path="/api",
    )


def clear_onboarding_cookie(response: Response) -> None:
    response.delete_cookie(
        ONBOARDING_COOKIE_NAME, httponly=True, secure=SECURE_COOKIE, samesite="lax", path="/api",
    )


def draft_payload(draft: TemporaryOnboarding):
    return {"id": draft.id, "answers": draft.answers, "plan": draft.route_plan, "expires_at": draft.expires_at}


def create_draft(db: Session, previous_token: str | None, answers: Questionnaire, result: GenerationResult):
    token = token_urlsafe(32)
    revoke_draft(db, previous_token)
    now = db.scalar(select(func.clock_timestamp()))
    draft = TemporaryOnboarding(
        token_hash=token_digest(token),
        answers=answers.model_dump(mode="json"),
        route_plan={**result.model_dump(mode="json"), "progress_by_route": {}},
        consent_version=CONSENT_VERSION,
        consent_recorded_at=now,
        expires_at=now + timedelta(seconds=ONBOARDING_SECONDS),
    )
    db.add(draft)
    db.commit()
    return draft, token


def revoke_draft(db: Session, token: str | None) -> None:
    digest = token_digest(token)
    if digest:
        records.remove_draft(db, digest)


def find_draft(db: Session, token: str | None, *, lock: bool = False) -> TemporaryOnboarding | None:
    digest = token_digest(token)
    if not digest:
        return None
    return records.active_draft(db, digest, lock=lock)


def require_draft(draft: TemporaryOnboarding | None, expected_id: UUID | None) -> TemporaryOnboarding:
    if draft is None or draft.id != expected_id:
        raise HTTPException(410, "Временный план недоступен. Открой анкету заново, чтобы продолжить.")
    return draft


def plan_with_progress(plan: dict, selection: OnboardingSelection) -> dict:
    try:
        return SavedPlan(routes=plan["routes"], progress_by_route=selection.progress_by_route).model_dump(mode="json")
    except ValidationError:
        raise HTTPException(422, "Проверь выбранные маршруты и выполненные шаги.") from None


def claim_onboarding(db: Session, account_id: int, token: str | None, selection: OnboardingSelection) -> UserOnboarding:
    draft = require_draft(find_draft(db, token, lock=True), selection.onboarding_id)
    saved = records.save_from_draft(db, account_id, draft, plan_with_progress(draft.route_plan, selection))
    db.delete(draft)
    return saved


def save_account_progress(db: Session, account_id: int, selection: OnboardingSelection) -> UserOnboarding:
    onboarding = records.saved_onboarding(db, account_id, lock=True)
    if onboarding is None or onboarding.route_plan is None:
        raise HTTPException(404, "Сначала пройди анкету.")
    onboarding.route_plan = plan_with_progress(onboarding.route_plan, selection)
    onboarding.updated_at = func.now()
    return onboarding
