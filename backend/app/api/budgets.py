from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import ALL_CATEGORIES, NEEDS_REVIEW_CATEGORY
from app.core.security import get_current_user
from app.db.database import get_db
from app.models.phase6 import Budget, BudgetAlert
from app.models.user import User
from app.schemas.phase6 import (
    BudgetAlertResponse,
    BudgetCreate,
    BudgetProgressResponse,
    BudgetSummaryResponse,
    BudgetUpdate,
)
from app.services import budget_service

router = APIRouter(prefix="/budgets", tags=["Budgets"])


@router.get("/summary", response_model=BudgetSummaryResponse)
def read_budgets_summary(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    active_only: bool = Query(default=True),
):
    return budget_service.get_budgets_summary(
        db,
        current_user.id,
        tz_name=current_user.preferred_timezone,
        active_only=active_only,
    )


@router.get("/alerts", response_model=list[BudgetAlertResponse])
def list_budget_alerts(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    unread_only: bool = Query(default=False),
):
    cond = [BudgetAlert.owner_id == current_user.id]
    if unread_only:
        cond.append(BudgetAlert.is_read.is_(False))
    rows = db.scalars(
        select(BudgetAlert).where(*cond).order_by(BudgetAlert.triggered_at.desc(), BudgetAlert.id.desc())
    ).all()
    return [BudgetAlertResponse.model_validate(r) for r in rows]


@router.patch("/alerts/{alert_id}/read", response_model=BudgetAlertResponse)
def mark_budget_alert_read(
    alert_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    alert = db.scalar(
        select(BudgetAlert).where(
            BudgetAlert.id == alert_id,
            BudgetAlert.owner_id == current_user.id,
        )
    )
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Budget alert not found.")
    alert.is_read = True
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return BudgetAlertResponse.model_validate(alert)


@router.post("", response_model=BudgetProgressResponse, status_code=status.HTTP_201_CREATED)
def create_budget(
    payload: BudgetCreate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    if payload.start_date > payload.end_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="start_date cannot be after end_date.",
        )

    cat = payload.category.strip() if payload.category else None
    subcat = payload.subcategory.strip() if payload.subcategory else None

    if payload.scope == "overall":
        cat = None
        subcat = None
    elif payload.scope == "category":
        if not cat or cat not in ALL_CATEGORIES or cat == NEEDS_REVIEW_CATEGORY:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Please select a valid category for a category budget.",
            )
        subcat = None
    elif payload.scope == "subcategory":
        if not cat or cat not in ALL_CATEGORIES or not subcat:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Please specify both category and subcategory for a subcategory budget.",
            )

    dup = budget_service.find_duplicate_active_budget(
        db, current_user.id, payload.scope, cat, subcat, payload.start_date, payload.end_date
    )
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An active budget already exists for this scope and overlapping period.",
        )

    budget = Budget(
        owner_id=current_user.id,
        scope=payload.scope,
        category=cat,
        subcategory=subcat,
        amount=payload.amount,
        period_type=payload.period_type,
        start_date=payload.start_date,
        end_date=payload.end_date,
        is_recurring=payload.is_recurring,
        alert_thresholds=",".join(str(v) for v in payload.alert_thresholds),
        description=payload.description.strip() if payload.description else None,
        is_active=True,
    )
    db.add(budget)
    db.commit()
    db.refresh(budget)
    return budget_service.build_budget_progress(
        db, budget, tz_name=current_user.preferred_timezone, generate_alerts=True
    )


@router.get("", response_model=list[BudgetProgressResponse])
def list_budgets(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    active_only: bool = Query(default=False),
):
    cond = [Budget.owner_id == current_user.id]
    if active_only:
        cond.append(Budget.is_active.is_(True))
    rows = db.scalars(
        select(Budget).where(*cond).order_by(Budget.is_active.desc(), Budget.start_date.desc())
    ).all()
    return [
        budget_service.build_budget_progress(
            db, b, tz_name=current_user.preferred_timezone, generate_alerts=True
        )
        for b in rows
    ]


@router.get("/{budget_id}", response_model=BudgetProgressResponse)
def get_budget(
    budget_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    budget = db.scalar(
        select(Budget).where(Budget.id == budget_id, Budget.owner_id == current_user.id)
    )
    if budget is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Budget not found.")
    return budget_service.build_budget_progress(
        db, budget, tz_name=current_user.preferred_timezone, generate_alerts=True
    )


@router.patch("/{budget_id}", response_model=BudgetProgressResponse)
def update_budget(
    budget_id: int,
    payload: BudgetUpdate,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    budget = db.scalar(
        select(Budget).where(Budget.id == budget_id, Budget.owner_id == current_user.id)
    )
    if budget is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Budget not found.")

    new_start = payload.start_date or budget.start_date
    new_end = payload.end_date or budget.end_date
    if new_start > new_end:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="start_date cannot be after end_date.",
        )

    if payload.amount is not None:
        budget.amount = payload.amount
    if payload.start_date is not None:
        budget.start_date = payload.start_date
    if payload.end_date is not None:
        budget.end_date = payload.end_date
    if payload.is_recurring is not None:
        budget.is_recurring = payload.is_recurring
    if payload.alert_thresholds is not None:
        clean = sorted({int(v) for v in payload.alert_thresholds if 1 <= int(v) <= 200})
        if clean:
            budget.alert_thresholds = ",".join(str(v) for v in clean)
    if payload.description is not None:
        budget.description = payload.description.strip() or None
    if payload.is_active is not None:
        budget.is_active = payload.is_active

    db.add(budget)
    db.commit()
    db.refresh(budget)

    if payload.reset_alerts:
        budget_service.reset_budget_alerts(db, current_user.id, budget.id)

    return budget_service.build_budget_progress(
        db, budget, tz_name=current_user.preferred_timezone, generate_alerts=True
    )


@router.delete("/{budget_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_budget(
    budget_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    budget = db.scalar(
        select(Budget).where(Budget.id == budget_id, Budget.owner_id == current_user.id)
    )
    if budget is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Budget not found.")
    db.delete(budget)
    db.commit()
    return None
