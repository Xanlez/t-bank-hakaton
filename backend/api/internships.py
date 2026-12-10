from typing import Annotated

import psycopg
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StringConstraints

from ..services.internships.agent import answer
from .dependencies import write_dependencies


router = APIRouter(prefix="/api")


class InternshipQuestion(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=300)]


@router.post("/internships/ask", dependencies=write_dependencies)
def ask_internships(request: InternshipQuestion):
    try:
        return answer(request.question)
    except (RuntimeError, psycopg.OperationalError, psycopg.errors.UndefinedTable) as error:
        raise HTTPException(503, "Каталог стажировок временно недоступен.") from error
