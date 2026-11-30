from typing import Annotated

from fastapi import APIRouter
from pydantic import BaseModel, Field, StringConstraints

from .services.knowledge_editor import save_answer

router = APIRouter(prefix="/api/knowledge")


class AnswerInput(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    answer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1800)]
    revision: str | None = Field(default=None, max_length=64)


@router.post("/responses")
def save_response(data: AnswerInput) -> dict:
    save_answer(data.question, data.answer, data.revision)
    return {"answer": data.answer}
