from typing import Annotated

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, StringConstraints

from ..config import ONBOARDING_COOKIE_NAME
from ..db.session import DatabaseSession
from ..services.assistant import (
    MAX_HISTORY,
    MAX_QUESTION_LENGTH,
    MAX_REPLY_LENGTH,
    ChatUnavailable,
    ask_hades_chat,
)
from ..services.user_context import build_user_context
from .dependencies import SessionAccount, write_dependencies


router = APIRouter(prefix="/api")
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_LENGTH)]


class ChatTurn(BaseModel):
    question: Question
    reply: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_REPLY_LENGTH)]


class AssistantQuestion(BaseModel):
    question: Question
    history: list[ChatTurn] = Field(default_factory=list, max_length=MAX_HISTORY)


@router.post("/assistant/ask", dependencies=write_dependencies)
def ask_assistant(
    request: AssistantQuestion,
    http_request: Request = None,
    account: SessionAccount = None,
    db: DatabaseSession = None,
):
    history = [{"question": turn.question, "reply": turn.reply} for turn in request.history]
    user_context = ""
    if db is not None and (account is not None or http_request is not None):
        token = http_request.cookies.get(ONBOARDING_COOKIE_NAME) if http_request is not None else None
        user_context = build_user_context(db, account=account, onboarding_token=token)
    try:
        if user_context:
            return {"message": ask_hades_chat(request.question, history, user_context=user_context)}
        return {"message": ask_hades_chat(request.question, history)}
    except ChatUnavailable as error:
        raise HTTPException(503, str(error)) from error
