from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class SummaryResponse(BaseModel):
    total_income: Decimal
    total_expenses: Decimal
    net_cash_flow: Decimal
    refund_total: Decimal = Decimal("0.00")
    refund_count: int = 0
    net_spending_after_refunds: Decimal = Decimal("0.00")
    investment_total: Decimal = Decimal("0.00")
    financial_charges_total: Decimal = Decimal("0.00")
    average_transaction_amount: Decimal = Decimal("0.00")
    average_monthly_spending: Decimal = Decimal("0.00")
    transaction_count: int
    income_count: int
    expense_count: int
    needs_review_count: int
    highest_expense_amount: Decimal | None = None
    highest_expense_description: str | None = None
    highest_expense_date: date | None = None
    lowest_expense_amount: Decimal | None = None
    lowest_expense_description: str | None = None
    lowest_expense_date: date | None = None
    top_spending_category: str | None = None
    top_spending_category_amount: Decimal | None = None
    top_merchant: str | None = None
    top_merchant_amount: Decimal | None = None
    period_start: date | None = None
    period_end: date | None = None
    disclaimer: str = (
        "Net cash flow represents recorded income minus recorded expenses only. "
        "It does not represent your actual bank balance or verified savings."
    )


class MonthlyAnalyticsItem(BaseModel):
    month: str  # YYYY-MM
    label: str  # e.g., Dec 2026
    income: Decimal
    expenses: Decimal
    net_cash_flow: Decimal


class MonthlyAnalyticsResponse(BaseModel):
    months: list[MonthlyAnalyticsItem]


class CategoryAnalyticsItem(BaseModel):
    category: str
    total: Decimal
    transaction_count: int
    percentage: float


class CategoryAnalyticsResponse(BaseModel):
    transaction_type: str
    total: Decimal
    categories: list[CategoryAnalyticsItem]


class SubcategoryAnalyticsItem(BaseModel):
    category: str
    subcategory: str
    total: Decimal
    transaction_count: int
    percentage: float


class SubcategoryAnalyticsResponse(BaseModel):
    transaction_type: str
    total: Decimal
    subcategories: list[SubcategoryAnalyticsItem]


class MerchantAnalyticsItem(BaseModel):
    merchant: str
    total: Decimal
    transaction_count: int
    percentage: float


class MerchantAnalyticsResponse(BaseModel):
    transaction_type: str
    total: Decimal
    merchants: list[MerchantAnalyticsItem]


class TrendPoint(BaseModel):
    bucket: str
    label: str
    income: Decimal
    expenses: Decimal
    net_cash_flow: Decimal


class TrendsResponse(BaseModel):
    granularity: str  # daily | weekly | monthly
    points: list[TrendPoint]


class PeriodMetrics(BaseModel):
    label: str
    start_date: date
    end_date: date
    income: Decimal
    expenses: Decimal
    refunds: Decimal
    net_cash_flow: Decimal
    transaction_count: int


class ComparisonResponse(BaseModel):
    period_1: PeriodMetrics
    period_2: PeriodMetrics
    expense_difference: Decimal
    expense_percent_change: float | None = None
    income_difference: Decimal
    income_percent_change: float | None = None
