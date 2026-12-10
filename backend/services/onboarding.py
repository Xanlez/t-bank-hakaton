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
from ..db.models import Exam, Onboarding, TemporaryOnboarding, UserOnboarding
from ..schemas.routes import GenerationResult, OnboardingSelection, Questionnaire, SavedPlan
from .skill_graph import rebuild_skill_nodes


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


ANSWER_FIELDS = list(Questionnaire.model_fields)


def replace_exams(db: Session, account_id: int, exams: list[dict]) -> None:
    db.execute(delete(Exam).where(Exam.account_id == account_id))
    if exams:
        db.execute(insert(Exam), [{"account_id": account_id, **exam} for exam in exams])


def store_answers(db: Session, account_id: int, draft: TemporaryOnboarding) -> None:
    try:
        answers = Questionnaire.model_validate(draft.answers).model_dump(mode="json")
    except ValidationError:
        # The draft was created before the questionnaire changed.
        raise HTTPException(410, "Анкета обновилась. Пройди её заново, чтобы сохранить план.") from None
    statement = insert(Onboarding).values(
        account_id=account_id, **answers,
        consent_version=draft.consent_version, consent_recorded_at=draft.consent_recorded_at,
    )
    db.execute(statement.on_conflict_do_update(
        index_elements=[Onboarding.account_id],
        set_={
            **{name: statement.excluded[name] for name in [*ANSWER_FIELDS, "consent_version", "consent_recorded_at"]},
            "updated_at": func.now(),
        },
    ))


def exam_list(db: Session, account_id: int) -> list[dict]:
    exams = db.scalars(select(Exam).where(Exam.account_id == account_id).order_by(Exam.id))
    return [{"exam_type": exam.exam_type, "subject": exam.subject, "score": exam.score} for exam in exams]


def saved_answers(db: Session, account_id: int) -> dict | None:
    """Answers in the shape the questionnaire submits, so the form can be filled again."""
    # Answers are written with bulk statements, so a row loaded earlier in this session may be stale.
    onboarding = db.get(Onboarding, account_id, populate_existing=True)
    if onboarding is None:
        return None
    return {name: getattr(onboarding, name) for name in ANSWER_FIELDS}


def claim_onboarding(db: Session, account_id: int, token: str | None, selection: OnboardingSelection) -> UserOnboarding:
    draft = require_draft(find_draft(db, token, lock=True), selection.onboarding_id)
    store_answers(db, account_id, draft)
    rebuild_skill_nodes(db, account_id)
    statement = insert(UserOnboarding).values(
        account_id=account_id,
        route_plan=plan_with_progress(draft.route_plan, selection),
        consent_version=draft.consent_version,
        consent_recorded_at=draft.consent_recorded_at,
    )
    saved = db.scalars(statement.on_conflict_do_update(
        index_elements=[UserOnboarding.account_id],
        set_={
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
