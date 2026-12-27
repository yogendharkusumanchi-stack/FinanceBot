"""UTF-8 CSV export service with formula-injection protection."""
from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.phase6 import RecurringExpense
from app.models.transaction import Transaction
from app.services import analytics_service, budget_service, recurring_service
from app.services.assistant.date_parser import current_date_for_tz

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value: object) -> str:
    """Prevent CSV / Excel formula injection on untrusted text values."""
    if value is None:
        return ""
    text = str(value)
    if text and text[0] in FORMULA_PREFIXES:
        return "'" + text
    return text


def _build_csv(headers: list[str], rows: list[list[object]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(headers)
    for row in rows:
        writer.writerow([sanitize_csv_cell(cell) for cell in row])
    return buf.getvalue()


def export_transactions_csv(
    db: Session,
    owner_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
    category: str | None = None,
    subcategory: str | None = None,
    transaction_type: str | None = None,
    merchant: str | None = None,
    min_amount: Decimal | None = None,
    max_amount: Decimal | None = None,
) -> str:
    conditions = [Transaction.owner_id == owner_id]
    if start_date is not None:
        conditions.append(Transaction.transaction_date >= start_date)
    if end_date is not None:
        conditions.append(Transaction.transaction_date <= end_date)
    if category:
        conditions.append(Transaction.category == category)
    if subcategory:
        conditions.append(Transaction.subcategory == subcategory)
    if transaction_type:
        conditions.append(Transaction.transaction_type == transaction_type)
    if merchant:
        pattern = f"%{merchant.strip().lower()}%"
        conditions.append(func.lower(Transaction.merchant).like(pattern))
    if min_amount is not None:
        conditions.append(Transaction.amount >= min_amount)
    if max_amount is not None:
        conditions.append(Transaction.amount <= max_amount)

    rows_db = list(
        db.scalars(
            select(Transaction)
            .where(*conditions)
            .order_by(Transaction.transaction_date.desc(), Transaction.id.desc())
        ).all()
    )

    headers = [
        "Date",
        "Description",
        "Merchant",
        "Type",
        "Category",
        "Subcategory",
        "Amount (INR)",
        "Confidence",
        "Method",
        "Review Status",
        "Manually Corrected",
        "Notes",
    ]
    rows = [
        [
            t.transaction_date.isoformat(),
            t.description,
            t.merchant or "",
            t.transaction_type,
            t.category,
            t.subcategory or "",
            f"{Decimal(str(t.amount)):.2f}",
            f"{t.confidence:.2f}",
            t.categorization_source,
            t.review_status,
            "Yes" if t.is_corrected else "No",
            t.notes or "",
        ]
        for t in rows_db
    ]
    return _build_csv(headers, rows)


def export_analytics_csv(
    db: Session,
    owner_id: int,
    report_type: str = "categories",
    transaction_type: str = "expense",
    start_date: date | None = None,
    end_date: date | None = None,
) -> str:
    if report_type == "monthly":
        data = analytics_service.get_monthly_spending(db, owner_id, start_date, end_date)
        headers = ["Month", "Label", "Income (INR)", "Expenses (INR)", "Net Cash Flow (INR)"]
        rows = [
            [m.month, m.label, f"{m.income:.2f}", f"{m.expenses:.2f}", f"{m.net_cash_flow:.2f}"]
            for m in data.months
        ]
        return _build_csv(headers, rows)

    if report_type == "merchants":
        data = analytics_service.get_merchant_breakdown(
            db, owner_id, transaction_type=transaction_type, start_date=start_date, end_date=end_date, limit=200
        )
        headers = ["Merchant", "Transactions", "Total (INR)", "Share (%)"]
        rows = [
            [m.merchant, m.transaction_count, f"{m.total:.2f}", f"{m.percentage:.1f}"]
            for m in data.merchants
        ]
        return _build_csv(headers, rows)

    # default: categories
    data = analytics_service.get_category_breakdown(
        db, owner_id, transaction_type=transaction_type, start_date=start_date, end_date=end_date
    )
    headers = ["Category", "Transactions", "Total (INR)", "Share (%)"]
    rows = [
        [c.category, c.transaction_count, f"{c.total:.2f}", f"{c.percentage:.1f}"]
        for c in data.categories
    ]
    return _build_csv(headers, rows)


def export_budgets_csv(db: Session, owner_id: int, tz_name: str | None = None) -> str:
    summary = budget_service.get_budgets_summary(db, owner_id, tz_name=tz_name, active_only=False)
    headers = [
        "Scope",
        "Category",
        "Subcategory",
        "Start Date",
        "End Date",
        "Budget (INR)",
        "Spent (INR)",
        "Remaining (INR)",
        "Used (%)",
        "Projected (INR)",
        "Status",
        "Active",
        "Description",
    ]
    rows = [
        [
            b.scope,
            b.category or "All Categories",
            b.subcategory or "",
            b.start_date.isoformat(),
            b.end_date.isoformat(),
            f"{b.amount:.2f}",
            f"{b.spent:.2f}",
            f"{b.remaining:.2f}",
            f"{b.percent_consumed:.1f}",
            f"{b.projected_spending:.2f}",
            b.status,
            "Yes" if b.is_active else "No",
            b.description or "",
        ]
        for b in summary.budgets
    ]
    return _build_csv(headers, rows)


def export_recurring_csv(db: Session, owner_id: int, tz_name: str | None = None) -> str:
    today = current_date_for_tz(tz_name)
    recs = list(
        db.scalars(
            select(RecurringExpense)
            .where(RecurringExpense.owner_id == owner_id)
            .order_by(RecurringExpense.next_expected_date.asc())
        ).all()
    )
    headers = [
        "Merchant",
        "Category",
        "Subcategory",
        "Typical Amount (INR)",
        "Frequency",
        "Last Payment Date",
        "Next Expected Date",
        "Observed Payments",
        "Confidence",
        "Status",
        "Reminder Status",
        "Notes",
    ]
    rows = []
    for r in recs:
        item = recurring_service.to_recurring_response(r, today)
        rows.append(
            [
                item.merchant,
                item.category,
                item.subcategory or "",
                f"{item.typical_amount:.2f}",
                item.frequency,
                item.last_payment_date.isoformat(),
                item.next_expected_date.isoformat(),
                item.observed_count,
                f"{item.confidence:.2f}",
                item.status,
                item.reminder_status,
                item.notes or "",
            ]
        )
    return _build_csv(headers, rows)
