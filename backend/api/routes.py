from fastapi import APIRouter, HTTPException

from ..db.session import DatabaseSession
from ..schemas.routes import GenerationResult, Questionnaire, QuizProfile, RoutePreferences
from ..services.auth import account_response
from ..services.profiles import store_profile
from ..services.route_generation import generate_routes
from .dependencies import SessionAccount, write_dependencies


router = APIRouter(prefix="/api")


@router.post("/routes", response_model=GenerationResult, dependencies=write_dependencies)
def propose_routes(answers: Questionnaire):
    preferences = RoutePreferences.model_validate(answers.model_dump(exclude={"consent"}))
    return generate_routes(preferences)


@router.put("/profile", dependencies=write_dependencies)
def save_profile(profile: QuizProfile, account: SessionAccount, db: DatabaseSession):
    if account is None:
        raise HTTPException(401, "Войди, чтобы сохранить маршрут.")
    saved = store_profile(db, account.id, profile)
    return account_response(account.email, saved)
