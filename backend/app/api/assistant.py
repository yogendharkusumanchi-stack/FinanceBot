from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.rate_limit import limit_assistant
from app.core.security import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.schemas.assistant import (
    AssistantQueryRequest,
    AssistantQueryResponse,
    ClearContextRequest,
)
from app.services.assistant_service import (
    SUPPORTED_EXAMPLES,
    answer_financial_question,
    clear_assistant_context,
)

router = APIRouter(prefix="/assistant", tags=["Financial Assistant"])


@router.post("/query", response_model=AssistantQueryResponse, dependencies=[Depends(limit_assistant)])
def query_assistant(
    payload: AssistantQueryRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    return answer_financial_question(
        question=payload.question,
        owner_id=current_user.id,
        db=db,
        tz_name=current_user.preferred_timezone,
        session_id=payload.session_id,
        reset_context=payload.reset_context,
    )


@router.post("/context/clear")
def clear_context(
    payload: ClearContextRequest,
    current_user: Annotated[User, Depends(get_current_user)],
):
    clear_assistant_context(owner_id=current_user.id, session_id=payload.session_id)
    return {"status": "cleared"}


@router.get("/suggestions", response_model=list[str])
def get_suggestions():
    return SUPPORTED_EXAMPLES
