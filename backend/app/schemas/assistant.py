from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class AssistantQueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    session_id: str | None = Field(default=None, max_length=120)
    reset_context: bool = False


class AssistantQueryResponse(BaseModel):
    question: str
    intent: str
    understood: bool
    answer: str
    parameters: dict[str, Any]
    data: dict[str, Any]
    disclaimer: str | None = None
    session_id: str | None = None
    follow_up_used: bool = False
    needs_clarification: bool = False


class ClearContextRequest(BaseModel):
    session_id: str | None = Field(default=None, max_length=120)
