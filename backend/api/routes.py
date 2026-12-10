from fastapi import APIRouter, HTTPException, Request, Response

from ..config import ONBOARDING_COOKIE_NAME
from ..db.session import DatabaseSession
from ..schemas.routes import GenerationResult, OnboardingSelection, Questionnaire, RoutePreferences
from ..services.auth import account_response
from ..services.onboarding import (
    claim_onboarding,
    clear_onboarding_cookie,
    create_draft,
    draft_payload,
    find_draft,
    plan_with_progress,
    require_draft,
    save_account_progress,
    set_onboarding_cookie,
)
from ..services.route_generation import generate_routes
from .dependencies import SessionAccount, write_dependencies


router = APIRouter(prefix="/api")


class OnboardingResult(GenerationResult):
    onboarding_id: str


@router.post("/routes", response_model=OnboardingResult, dependencies=write_dependencies)
def propose_routes(answers: Questionnaire, request: Request, response: Response, db: DatabaseSession):
    preferences = RoutePreferences.model_validate(answers.model_dump(exclude={"age_group", "consent_processing", "consent_parent"}))
    result = generate_routes(preferences)
    draft, token = create_draft(db, request.cookies.get(ONBOARDING_COOKIE_NAME), answers, result)
    set_onboarding_cookie(response, token)
    return OnboardingResult(routes=result.routes, onboarding_id=str(draft.id))


@router.get("/onboarding")
def onboarding(request: Request, db: DatabaseSession):
    draft = find_draft(db, request.cookies.get(ONBOARDING_COOKIE_NAME))
    return {"onboarding": draft_payload(draft) if draft is not None else None}


@router.patch("/onboarding", status_code=204, dependencies=write_dependencies)
def update_onboarding(selection: OnboardingSelection, request: Request, db: DatabaseSession):
    draft = require_draft(find_draft(db, request.cookies.get(ONBOARDING_COOKIE_NAME), lock=True), selection.onboarding_id)
    draft.route_plan = plan_with_progress(draft.route_plan, selection)
    db.commit()


@router.put("/profile", dependencies=write_dependencies)
def save_profile(selection: OnboardingSelection, request: Request, response: Response, account: SessionAccount, db: DatabaseSession):
    if account is None:
        raise HTTPException(401, "Войди, чтобы сохранить маршрут.")
    if selection.onboarding_id is not None:
        saved = claim_onboarding(db, account.id, request.cookies.get(ONBOARDING_COOKIE_NAME), selection)
        clear_onboarding_cookie(response)
    else:
        saved = save_account_progress(db, account.id, selection)
    db.commit()
    return account_response(db, account, saved)
