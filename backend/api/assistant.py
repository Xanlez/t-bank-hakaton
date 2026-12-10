from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from ..services.assistant import (
    MAX_HISTORY,
    MAX_QUESTION_LENGTH,
    MAX_REPLY_LENGTH,
    ChatUnavailable,
    ask_hades_chat,
)
from .dependencies import write_dependencies


router = APIRouter(prefix="/api")
Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_LENGTH)]


class ChatTurn(BaseModel):
    question: Question
    reply: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_REPLY_LENGTH)]


class AssistantQuestion(BaseModel):
    question: Question
    history: list[ChatTurn] = Field(default_factory=list, max_length=MAX_HISTORY)


@router.post("/assistant/ask", dependencies=write_dependencies)
def ask_assistant(request: AssistantQuestion):
    history = [{"question": turn.question, "reply": turn.reply} for turn in request.history]
    try:
        return {"message": ask_hades_chat(request.question, history)}
    except ChatUnavailable as error:
        raise HTTPException(503, str(error)) from error
