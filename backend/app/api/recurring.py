from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.database import get_db
from app.models.phase6 import RecurringExpense
from app.models.user import User
from app.schemas.phase6 import (
    RecurringDetectResponse,
    RecurringExpenseResponse,
    RecurringUpdate,
)
from app.services import recurring_service
from app.services.assistant.date_parser import current_date_for_tz

router = APIRouter(prefix="/recurring-expenses", tags=["Recurring Expenses"])


@router.get("", response_model=list[RecurringExpenseResponse])
def list_recurring_expenses(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    include_rejected: bool = Query(default=False),
    soon_days: int = Query(default=7, ge=1, le=60),
):
    today = current_date_for_tz(current_user.preferred_timezone)
    cond = [RecurringExpense.owner_id == current_user.id]
    if not include_rejected:
        cond.append(RecurringExpense.status != "rejected")
    rows = list(
        db.scalars(
            select(RecurringExpense)
            .where(*cond)
            .order_by(RecurringExpense.next_expected_date.asc(), RecurringExpense.id.desc())
        ).all()
    )
    return [recurring_service.to_recurring_response(r, today, soon_window_days=soon_days) for r in rows]


@router.post("/detect", response_model=RecurringDetectResponse)
def detect_recurring(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    soon_days: int = Query(default=7, ge=1, le=60),
):
    return recurring_service.detect_recurring_expenses(
        db,
        owner_id=current_user.id,
        tz_name=current_user.preferred_timezone,
        soon_window_days=soon_days,
    )


@router.post("/{recurring_id}/confirm", response_model=RecurringExpenseResponse)
def confirm_recurring(
    recurring_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    rec = db.scalar(
        select(RecurringExpense).where(
            RecurringExpense.id == recurring_id,
            RecurringExpense.owner_id == current_user.id,
        )
    )
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recurring expense not found.",
        )
    rec.status = "confirmed"
    db.add(rec)
    db.commit()
    db.refresh(rec)
    today = current_date_for_tz(current_user.preferred_timezone)
    return recurring_service.to_recurring_response(rec, today)


@router.patch("/{recurring_id}", response_model=RecurringExpenseResponse)
def update_recurring(
    recurring_id: int,
    payload: RecurringUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    rec = db.scalar(
        select(RecurringExpense).where(
            RecurringExpense.id == recurring_id,
            RecurringExpense.owner_id == current_user.id,
        )
    )
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recurring expense not found.",
        )
    if payload.merchant is not None:
        rec.merchant = payload.merchant.strip()
    if payload.category is not None:
        rec.category = payload.category.strip()
    if payload.subcategory is not None:
        rec.subcategory = payload.subcategory.strip() or None
    if payload.typical_amount is not None:
        rec.typical_amount = payload.typical_amount
    if payload.frequency is not None:
        rec.frequency = payload.frequency
    if payload.next_expected_date is not None:
        rec.next_expected_date = payload.next_expected_date
    if payload.status is not None:
        rec.status = payload.status
    if payload.notes is not None:
        rec.notes = payload.notes.strip() or None

    db.add(rec)
    db.commit()
    db.refresh(rec)
    today = current_date_for_tz(current_user.preferred_timezone)
    return recurring_service.to_recurring_response(rec, today)


@router.delete("/{recurring_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_recurring(
    recurring_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    rec = db.scalar(
        select(RecurringExpense).where(
            RecurringExpense.id == recurring_id,
            RecurringExpense.owner_id == current_user.id,
        )
    )
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Recurring expense not found.",
        )
    db.delete(rec)
    db.commit()
    return None
