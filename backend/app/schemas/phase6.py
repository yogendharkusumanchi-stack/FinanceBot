from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

BudgetScope = Literal["overall", "category", "subcategory"]
BudgetPeriodType = Literal["monthly", "custom"]
RecurringFrequency = Literal["weekly", "monthly", "quarterly", "annual"]
RecurringStatus = Literal["detected", "confirmed", "paused", "rejected"]


# --- Budgets ---
class BudgetCreate(BaseModel):
    scope: BudgetScope = "category"
    category: str | None = Field(default=None, max_length=80)
    subcategory: str | None = Field(default=None, max_length=80)
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    period_type: BudgetPeriodType = "monthly"
    start_date: date
    end_date: date
    is_recurring: bool = True
    alert_thresholds: list[int] = Field(default_factory=lambda: [50, 75, 90, 100])
    description: str | None = Field(default=None, max_length=300)

    @field_validator("alert_thresholds")
    @classmethod
    def validate_thresholds(cls, vals: list[int]) -> list[int]:
        clean = sorted({int(v) for v in vals if 1 <= int(v) <= 200})
        return clean or [50, 75, 90, 100]


class BudgetUpdate(BaseModel):
    amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    start_date: date | None = None
    end_date: date | None = None
    is_recurring: bool | None = None
    alert_thresholds: list[int] | None = None
    description: str | None = Field(default=None, max_length=300)
    is_active: bool | None = None
    reset_alerts: bool = False


class BudgetProgressResponse(BaseModel):
    id: int
    owner_id: int
    scope: str
    category: str | None
    subcategory: str | None
    amount: Decimal
    period_type: str
    start_date: date
    end_date: date
    is_recurring: bool
    alert_thresholds: list[int]
    description: str | None
    is_active: bool
    spent: Decimal
    remaining: Decimal
    percent_consumed: float
    days_remaining: int
    projected_spending: Decimal
    status: str  # normal | warning | exceeded
    created_at: datetime


class BudgetSummaryResponse(BaseModel):
    total_budgeted: Decimal
    total_spent: Decimal
    total_remaining: Decimal
    overall_percent_consumed: float
    active_budget_count: int
    warning_count: int
    exceeded_count: int
    unread_alert_count: int
    budgets: list[BudgetProgressResponse]


class BudgetAlertResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    budget_id: int
    period_start: date
    period_end: date
    threshold_percent: int
    amount_spent: Decimal
    budget_amount: Decimal
    percent_consumed: float
    title: str
    message: str
    category: str | None
    is_read: bool
    triggered_at: datetime


# --- Recurring Expenses ---
class RecurringExpenseResponse(BaseModel):
    id: int
    merchant: str
    category: str
    subcategory: str | None
    typical_amount: Decimal
    frequency: str
    last_payment_date: date
    next_expected_date: date
    observed_count: int
    confidence: float
    status: str
    reminder_status: str  # overdue | due_today | due_soon | upcoming_this_month | later | paused | rejected
    days_until_due: int
    notes: str | None
    created_at: datetime


class RecurringDetectResponse(BaseModel):
    analyzed_transactions: int
    newly_detected: int
    updated_existing: int
    items: list[RecurringExpenseResponse]


class RecurringUpdate(BaseModel):
    merchant: str | None = Field(default=None, min_length=1, max_length=200)
    category: str | None = Field(default=None, max_length=80)
    subcategory: str | None = Field(default=None, max_length=80)
    typical_amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    frequency: RecurringFrequency | None = None
    next_expected_date: date | None = None
    status: RecurringStatus | None = None
    notes: str | None = Field(default=None, max_length=300)


# --- Notifications ---
class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: str
    title: str
    message: str
    category: str | None
    severity: str
    reference_type: str | None
    reference_id: int | None
    is_read: bool
    created_at: datetime


class NotificationListResponse(BaseModel):
    items: list[NotificationResponse]
    total: int
    unread_count: int
