from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.schemas.analytics import (
    CategoryAnalyticsResponse,
    ComparisonResponse,
    MerchantAnalyticsResponse,
    MonthlyAnalyticsResponse,
    SubcategoryAnalyticsResponse,
    SummaryResponse,
    TrendsResponse,
)
from app.services import analytics_service
from app.services.assistant.date_parser import (
    current_date_for_tz,
    prev_month_bounds,
    this_month_bounds,
)

router = APIRouter(tags=["Analytics"])


def _validate_date_range(start_date: date | None, end_date: date | None) -> None:
    if start_date is not None and end_date is not None and start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="start_date cannot be after end_date.",
        )


@router.get("/summary", response_model=SummaryResponse)
@router.get("/analytics/summary", response_model=SummaryResponse)
def read_summary(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
):
    _validate_date_range(start_date, end_date)
    return analytics_service.get_summary(db, current_user.id, start_date, end_date)


@router.get("/analytics/monthly", response_model=MonthlyAnalyticsResponse)
def read_monthly_analytics(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
):
    _validate_date_range(start_date, end_date)
    return analytics_service.get_monthly_spending(db, current_user.id, start_date, end_date)


@router.get("/analytics/categories", response_model=CategoryAnalyticsResponse)
def read_category_analytics(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    transaction_type: Literal["income", "expense"] = Query(default="expense"),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
):
    _validate_date_range(start_date, end_date)
    return analytics_service.get_category_breakdown(
        db,
        current_user.id,
        transaction_type=transaction_type,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/analytics/subcategories", response_model=SubcategoryAnalyticsResponse)
def read_subcategory_analytics(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    transaction_type: Literal["income", "expense"] = Query(default="expense"),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
):
    _validate_date_range(start_date, end_date)
    return analytics_service.get_subcategory_breakdown(
        db,
        current_user.id,
        transaction_type=transaction_type,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )


@router.get("/analytics/merchants", response_model=MerchantAnalyticsResponse)
def read_merchant_analytics(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    transaction_type: Literal["income", "expense"] = Query(default="expense"),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=50),
):
    _validate_date_range(start_date, end_date)
    return analytics_service.get_merchant_breakdown(
        db,
        current_user.id,
        transaction_type=transaction_type,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )


@router.get("/analytics/trends", response_model=TrendsResponse)
def read_trends(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    granularity: Literal["daily", "weekly", "monthly"] = Query(default="monthly"),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
):
    _validate_date_range(start_date, end_date)
    return analytics_service.get_spending_trends(
        db,
        current_user.id,
        granularity=granularity,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/analytics/comparison", response_model=ComparisonResponse)
def read_comparison(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    period_1_start: date | None = Query(default=None),
    period_1_end: date | None = Query(default=None),
    period_2_start: date | None = Query(default=None),
    period_2_end: date | None = Query(default=None),
):
    if all(v is None for v in (period_1_start, period_1_end, period_2_start, period_2_end)):
        today = current_date_for_tz(current_user.preferred_timezone)
        p1 = prev_month_bounds(today)
        p2 = this_month_bounds(today)
        return analytics_service.get_period_comparison(
            db,
            current_user.id,
            p1.start_date,  # type: ignore[arg-type]
            p1.end_date,  # type: ignore[arg-type]
            p2.start_date,  # type: ignore[arg-type]
            p2.end_date,  # type: ignore[arg-type]
            p1_label=p1.label,
            p2_label=p2.label,
        )

    if any(v is None for v in (period_1_start, period_1_end, period_2_start, period_2_end)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide all four comparison dates or omit all four for default month-over-month comparison.",
        )

    _validate_date_range(period_1_start, period_1_end)
    _validate_date_range(period_2_start, period_2_end)
    return analytics_service.get_period_comparison(
        db,
        current_user.id,
        period_1_start,  # type: ignore[arg-type]
        period_1_end,  # type: ignore[arg-type]
        period_2_start,  # type: ignore[arg-type]
        period_2_end,  # type: ignore[arg-type]
    )
