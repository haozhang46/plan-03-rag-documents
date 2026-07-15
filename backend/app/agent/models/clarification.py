from typing import Literal

from pydantic import BaseModel, Field


class ClarificationOption(BaseModel):
    id: str
    label: str


class AskQuestionArgs(BaseModel):
    question: str
    options: list[ClarificationOption] = Field(min_length=1)
    allow_multiple: bool = False
    allow_free_text: bool = True


class ClarificationAnswerRequest(BaseModel):
    selected_option_ids: list[str] = Field(default_factory=list)
    free_text: str | None = None


class ClarificationRecord(BaseModel):
    thread_key: str
    clarification_id: str
    question: str
    options: list[ClarificationOption]
    allow_multiple: bool
    allow_free_text: bool
    status: Literal["pending", "answered", "cancelled"] = "pending"
    answer: dict | None = None
