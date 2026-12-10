from datetime import timedelta
from hashlib import sha256
from secrets import token_urlsafe
from uuid import UUID

from fastapi import HTTPException, Response
from pydantic import ValidationError
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..config import CONSENT_VERSION, ONBOARDING_COOKIE_NAME, ONBOARDING_SECONDS, SECURE_COOKIE
from ..db.models import TemporaryOnboarding, UserOnboarding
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
        db.execute(delete(TemporaryOnboarding).where(TemporaryOnboarding.token_hash == digest))


def find_draft(db: Session, token: str | None, *, lock: bool = False) -> TemporaryOnboarding | None:
    digest = token_digest(token)
    if not digest:
        return None
    query = select(TemporaryOnboarding).where(
        TemporaryOnboarding.token_hash == digest, TemporaryOnboarding.expires_at > func.clock_timestamp(),
    )
    return db.scalar(query.with_for_update() if lock else query)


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
    statement = insert(UserOnboarding).values(
        account_id=account_id,
        answers=draft.answers,
        route_plan=plan_with_progress(draft.route_plan, selection),
        consent_version=draft.consent_version,
        consent_recorded_at=draft.consent_recorded_at,
    )
    saved = db.scalars(statement.on_conflict_do_update(
        index_elements=[UserOnboarding.account_id],
        set_={
            "answers": statement.excluded.answers,
            "route_plan": statement.excluded.route_plan,
            "consent_version": statement.excluded.consent_version,
            "consent_recorded_at": statement.excluded.consent_recorded_at,
            "updated_at": func.now(),
        },
    ).returning(UserOnboarding), execution_options={"populate_existing": True}).one()
    db.delete(draft)
    return saved


def save_account_progress(db: Session, account_id: int, selection: OnboardingSelection) -> UserOnboarding:
    onboarding = db.scalar(select(UserOnboarding).where(UserOnboarding.account_id == account_id).with_for_update())
    if onboarding is None or onboarding.route_plan is None:
        raise HTTPException(404, "Сначала пройди анкету.")
    onboarding.route_plan = plan_with_progress(onboarding.route_plan, selection)
    onboarding.updated_at = func.now()
    return onboarding
