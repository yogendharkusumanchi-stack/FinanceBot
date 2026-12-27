from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.rate_limit import limit_export
from app.core.security import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.services import export_service

router = APIRouter(prefix="/exports", tags=["CSV Exports"], dependencies=[Depends(limit_export)])


def _csv_response(content: str, filename: str) -> Response:
    return Response(
        content=content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


def _validate_range(start_date: date | None, end_date: date | None) -> None:
    if start_date is not None and end_date is not None and start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="start_date cannot be after end_date.",
        )


@router.get("/transactions")
def export_transactions(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    category: str | None = Query(default=None, max_length=80),
    subcategory: str | None = Query(default=None, max_length=80),
    transaction_type: Literal["income", "expense"] | None = Query(default=None),
    merchant: str | None = Query(default=None, max_length=200),
    min_amount: Decimal | None = Query(default=None, ge=0),
    max_amount: Decimal | None = Query(default=None, ge=0),
):
    _validate_range(start_date, end_date)
    csv_text = export_service.export_transactions_csv(
        db=db,
        owner_id=current_user.id,
        start_date=start_date,
        end_date=end_date,
        category=category,
        subcategory=subcategory,
        transaction_type=transaction_type,
        merchant=merchant,
        min_amount=min_amount,
        max_amount=max_amount,
    )
    return _csv_response(csv_text, "transactions_export.csv")


@router.get("/analytics")
def export_analytics(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    report_type: Literal["categories", "monthly", "merchants"] = Query(default="categories"),
    transaction_type: Literal["income", "expense"] = Query(default="expense"),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
):
    _validate_range(start_date, end_date)
    csv_text = export_service.export_analytics_csv(
        db=db,
        owner_id=current_user.id,
        report_type=report_type,
        transaction_type=transaction_type,
        start_date=start_date,
        end_date=end_date,
    )
    return _csv_response(csv_text, f"analytics_{report_type}_export.csv")


@router.get("/budgets")
def export_budgets(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    csv_text = export_service.export_budgets_csv(
        db=db, owner_id=current_user.id, tz_name=current_user.preferred_timezone
    )
    return _csv_response(csv_text, "budgets_export.csv")


@router.get("/recurring-expenses")
def export_recurring(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    csv_text = export_service.export_recurring_csv(
        db=db, owner_id=current_user.id, tz_name=current_user.preferred_timezone
    )
    return _csv_response(csv_text, "recurring_expenses_export.csv")
