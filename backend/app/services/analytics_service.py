from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.constants import NEEDS_REVIEW_CATEGORY
from app.models.transaction import Transaction
from app.schemas.analytics import (
    CategoryAnalyticsItem,
    CategoryAnalyticsResponse,
    ComparisonResponse,
    MerchantAnalyticsItem,
    MerchantAnalyticsResponse,
    MonthlyAnalyticsItem,
    MonthlyAnalyticsResponse,
    PeriodMetrics,
    SubcategoryAnalyticsItem,
    SubcategoryAnalyticsResponse,
    SummaryResponse,
    TrendPoint,
    TrendsResponse,
)

ZERO = Decimal("0.00")


def _to_decimal(value: object) -> Decimal:
    if value is None:
        return ZERO
    if isinstance(value, Decimal):
        return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _apply_date_filters(stmt, start_date: date | None, end_date: date | None):
    if start_date is not None:
        stmt = stmt.where(Transaction.transaction_date >= start_date)
    if end_date is not None:
        stmt = stmt.where(Transaction.transaction_date <= end_date)
    return stmt


def get_total_income(
    db: Session,
    owner_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
) -> tuple[Decimal, int]:
    stmt = select(
        func.coalesce(func.sum(Transaction.amount), 0),
        func.count(Transaction.id),
    ).where(Transaction.owner_id == owner_id, Transaction.transaction_type == "income")
    stmt = _apply_date_filters(stmt, start_date, end_date)
    total, count = db.execute(stmt).one()
    return _to_decimal(total), int(count or 0)


def get_total_expenses(
    db: Session,
    owner_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
) -> tuple[Decimal, int]:
    stmt = select(
        func.coalesce(func.sum(Transaction.amount), 0),
        func.count(Transaction.id),
    ).where(Transaction.owner_id == owner_id, Transaction.transaction_type == "expense")
    stmt = _apply_date_filters(stmt, start_date, end_date)
    total, count = db.execute(stmt).one()
    return _to_decimal(total), int(count or 0)


def get_net_cash_flow(
    db: Session,
    owner_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
) -> tuple[Decimal, Decimal, Decimal]:
    income, _ = get_total_income(db, owner_id, start_date, end_date)
    expenses, _ = get_total_expenses(db, owner_id, start_date, end_date)
    return income, expenses, (income - expenses).quantize(Decimal("0.01"))


def get_category_spending(
    db: Session,
    owner_id: int,
    category: str,
    start_date: date | None = None,
    end_date: date | None = None,
    transaction_type: str = "expense",
) -> tuple[Decimal, int, list[Transaction]]:
    stmt = select(Transaction).where(
        Transaction.owner_id == owner_id,
        Transaction.category == category,
        Transaction.transaction_type == transaction_type,
    )
    stmt = _apply_date_filters(stmt, start_date, end_date)
    stmt = stmt.order_by(Transaction.transaction_date.desc(), Transaction.id.desc())
    rows = list(db.scalars(stmt).all())
    total = sum((_to_decimal(r.amount) for r in rows), ZERO)
    return total, len(rows), rows


def get_highest_expense(
    db: Session,
    owner_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
) -> Transaction | None:
    stmt = select(Transaction).where(
        Transaction.owner_id == owner_id,
        Transaction.transaction_type == "expense",
    )
    stmt = _apply_date_filters(stmt, start_date, end_date)
    stmt = stmt.order_by(Transaction.amount.desc(), Transaction.transaction_date.desc()).limit(1)
    return db.scalars(stmt).first()


def get_lowest_expense(
    db: Session,
    owner_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
) -> Transaction | None:
    stmt = select(Transaction).where(
        Transaction.owner_id == owner_id,
        Transaction.transaction_type == "expense",
    )
    stmt = _apply_date_filters(stmt, start_date, end_date)
    stmt = stmt.order_by(Transaction.amount.asc(), Transaction.transaction_date.desc()).limit(1)
    return db.scalars(stmt).first()


def get_top_spending_category(
    db: Session,
    owner_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
) -> tuple[str, Decimal, int] | None:
    stmt = (
        select(
            Transaction.category,
            func.sum(Transaction.amount).label("total"),
            func.count(Transaction.id).label("cnt"),
        )
        .where(
            Transaction.owner_id == owner_id,
            Transaction.transaction_type == "expense",
        )
        .group_by(Transaction.category)
        .order_by(func.sum(Transaction.amount).desc())
        .limit(1)
    )
    stmt = _apply_date_filters(stmt, start_date, end_date)
    row = db.execute(stmt).first()
    if row is None:
        return None
    return str(row[0]), _to_decimal(row[1]), int(row[2])


def get_needs_review_count(
    db: Session,
    owner_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
) -> int:
    stmt = select(func.count(Transaction.id)).where(
        Transaction.owner_id == owner_id,
        Transaction.category == NEEDS_REVIEW_CATEGORY,
    )
    stmt = _apply_date_filters(stmt, start_date, end_date)
    return int(db.scalar(stmt) or 0)


def _sum_by_category_subcat(
    db: Session,
    owner_id: int,
    category: str,
    subcategory: str | None,
    transaction_type: str,
    start_date: date | None,
    end_date: date | None,
) -> Decimal:
    conditions = [
        Transaction.owner_id == owner_id,
        Transaction.category == category,
        Transaction.transaction_type == transaction_type,
    ]
    if subcategory is not None:
        conditions.append(Transaction.subcategory == subcategory)
    stmt = _apply_date_filters(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(*conditions),
        start_date,
        end_date,
    )
    return _to_decimal(db.scalar(stmt))


def get_summary(
    db: Session,
    owner_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
) -> SummaryResponse:
    total_income, income_count = get_total_income(db, owner_id, start_date, end_date)
    total_expenses, expense_count = get_total_expenses(db, owner_id, start_date, end_date)
    net_cash_flow = (total_income - total_expenses).quantize(Decimal("0.01"))
    needs_review_count = get_needs_review_count(db, owner_id, start_date, end_date)
    highest = get_highest_expense(db, owner_id, start_date, end_date)
    lowest = get_lowest_expense(db, owner_id, start_date, end_date)
    top_cat = get_top_spending_category(db, owner_id, start_date, end_date)

    # Refunds / Reversals (tracked separately from ordinary expenses)
    refund_stmt = _apply_date_filters(
        select(func.coalesce(func.sum(Transaction.amount), 0), func.count(Transaction.id)).where(
            Transaction.owner_id == owner_id,
            Transaction.category == "Refund / Reversal",
            Transaction.transaction_type == "income",
        ),
        start_date,
        end_date,
    )
    refund_total_raw, refund_cnt = db.execute(refund_stmt).one()
    refund_total = _to_decimal(refund_total_raw)
    net_spending = max(ZERO, (total_expenses - refund_total)).quantize(Decimal("0.01"))

    investment_total = _sum_by_category_subcat(
        db, owner_id, "Financial", "Investments", "expense", start_date, end_date
    )
    financial_charges_total = _sum_by_category_subcat(
        db, owner_id, "Financial", "Bank Charges", "expense", start_date, end_date
    )

    avg_txn = (
        (total_expenses / expense_count).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if expense_count > 0
        else ZERO
    )
    monthly = get_monthly_spending(db, owner_id, start_date, end_date)
    active_expense_months = [m.expenses for m in monthly.months if m.expenses > 0]
    avg_monthly = (
        (sum(active_expense_months, ZERO) / len(active_expense_months)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if active_expense_months
        else ZERO
    )

    merchants = get_merchant_breakdown(db, owner_id, "expense", start_date, end_date, limit=1)
    top_merch = merchants.merchants[0] if merchants.merchants else None

    return SummaryResponse(
        total_income=total_income,
        total_expenses=total_expenses,
        net_cash_flow=net_cash_flow,
        refund_total=refund_total,
        refund_count=int(refund_cnt or 0),
        net_spending_after_refunds=net_spending,
        investment_total=investment_total,
        financial_charges_total=financial_charges_total,
        average_transaction_amount=avg_txn,
        average_monthly_spending=avg_monthly,
        transaction_count=income_count + expense_count,
        income_count=income_count,
        expense_count=expense_count,
        needs_review_count=needs_review_count,
        highest_expense_amount=_to_decimal(highest.amount) if highest else None,
        highest_expense_description=highest.description if highest else None,
        highest_expense_date=highest.transaction_date if highest else None,
        lowest_expense_amount=_to_decimal(lowest.amount) if lowest else None,
        lowest_expense_description=lowest.description if lowest else None,
        lowest_expense_date=lowest.transaction_date if lowest else None,
        top_spending_category=top_cat[0] if top_cat else None,
        top_spending_category_amount=top_cat[1] if top_cat else None,
        top_merchant=top_merch.merchant if top_merch else None,
        top_merchant_amount=top_merch.total if top_merch else None,
        period_start=start_date,
        period_end=end_date,
    )


def get_monthly_spending(
    db: Session,
    owner_id: int,
    start_date: date | None = None,
    end_date: date | None = None,
) -> MonthlyAnalyticsResponse:
    stmt = select(
        Transaction.transaction_date,
        Transaction.transaction_type,
        Transaction.amount,
    ).where(Transaction.owner_id == owner_id)
    stmt = _apply_date_filters(stmt, start_date, end_date)
    stmt = stmt.order_by(Transaction.transaction_date.asc())

    buckets: dict[str, dict[str, Decimal]] = defaultdict(
        lambda: {"income": ZERO, "expenses": ZERO}
    )
    for txn_date, txn_type, amount in db.execute(stmt).all():
        key = f"{txn_date.year:04d}-{txn_date.month:02d}"
        amt = _to_decimal(amount)
        if txn_type == "income":
            buckets[key]["income"] += amt
        else:
            buckets[key]["expenses"] += amt

    items: list[MonthlyAnalyticsItem] = []
    for key in sorted(buckets.keys()):
        income = buckets[key]["income"].quantize(Decimal("0.01"))
        expenses = buckets[key]["expenses"].quantize(Decimal("0.01"))
        label = datetime.strptime(key, "%Y-%m").strftime("%b %Y")
        items.append(
            MonthlyAnalyticsItem(
                month=key,
                label=label,
                income=income,
                expenses=expenses,
                net_cash_flow=(income - expenses).quantize(Decimal("0.01")),
            )
        )
    return MonthlyAnalyticsResponse(months=items)


def get_category_breakdown(
    db: Session,
    owner_id: int,
    transaction_type: str = "expense",
    start_date: date | None = None,
    end_date: date | None = None,
) -> CategoryAnalyticsResponse:
    stmt = (
        select(
            Transaction.category,
            func.sum(Transaction.amount).label("total"),
            func.count(Transaction.id).label("cnt"),
        )
        .where(
            Transaction.owner_id == owner_id,
            Transaction.transaction_type == transaction_type,
        )
        .group_by(Transaction.category)
        .order_by(func.sum(Transaction.amount).desc())
    )
    stmt = _apply_date_filters(stmt, start_date, end_date)
    rows = db.execute(stmt).all()

    grand_total = sum((_to_decimal(r[1]) for r in rows), ZERO)
    categories: list[CategoryAnalyticsItem] = []
    for cat, total, cnt in rows:
        amt = _to_decimal(total)
        pct = float((amt / grand_total) * 100) if grand_total > 0 else 0.0
        categories.append(
            CategoryAnalyticsItem(
                category=str(cat),
                total=amt,
                transaction_count=int(cnt),
                percentage=round(pct, 1),
            )
        )

    return CategoryAnalyticsResponse(
        transaction_type=transaction_type,
        total=grand_total,
        categories=categories,
    )


def get_subcategory_breakdown(
    db: Session,
    owner_id: int,
    transaction_type: str = "expense",
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = 20,
) -> SubcategoryAnalyticsResponse:
    sub_col = func.coalesce(Transaction.subcategory, "Unspecified")
    stmt = (
        select(
            Transaction.category,
            sub_col.label("subcat"),
            func.sum(Transaction.amount).label("total"),
            func.count(Transaction.id).label("cnt"),
        )
        .where(
            Transaction.owner_id == owner_id,
            Transaction.transaction_type == transaction_type,
        )
        .group_by(Transaction.category, sub_col)
        .order_by(func.sum(Transaction.amount).desc())
    )
    stmt = _apply_date_filters(stmt, start_date, end_date)
    rows = db.execute(stmt).all()

    grand_total = sum((_to_decimal(r[2]) for r in rows), ZERO)
    items: list[SubcategoryAnalyticsItem] = []
    for cat, subcat, total, cnt in rows[:limit]:
        amt = _to_decimal(total)
        pct = float((amt / grand_total) * 100) if grand_total > 0 else 0.0
        items.append(
            SubcategoryAnalyticsItem(
                category=str(cat),
                subcategory=str(subcat),
                total=amt,
                transaction_count=int(cnt),
                percentage=round(pct, 1),
            )
        )
    return SubcategoryAnalyticsResponse(
        transaction_type=transaction_type,
        total=grand_total,
        subcategories=items,
    )


def get_merchant_breakdown(
    db: Session,
    owner_id: int,
    transaction_type: str = "expense",
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = 10,
) -> MerchantAnalyticsResponse:
    merch_col = func.coalesce(Transaction.merchant, "Unknown Merchant")
    stmt = (
        select(
            merch_col.label("merch"),
            func.sum(Transaction.amount).label("total"),
            func.count(Transaction.id).label("cnt"),
        )
        .where(
            Transaction.owner_id == owner_id,
            Transaction.transaction_type == transaction_type,
        )
        .group_by(merch_col)
        .order_by(func.sum(Transaction.amount).desc())
    )
    stmt = _apply_date_filters(stmt, start_date, end_date)
    rows = db.execute(stmt).all()

    grand_total = sum((_to_decimal(r[1]) for r in rows), ZERO)
    items: list[MerchantAnalyticsItem] = []
    for merch, total, cnt in rows[:limit]:
        amt = _to_decimal(total)
        pct = float((amt / grand_total) * 100) if grand_total > 0 else 0.0
        items.append(
            MerchantAnalyticsItem(
                merchant=str(merch),
                total=amt,
                transaction_count=int(cnt),
                percentage=round(pct, 1),
            )
        )
    return MerchantAnalyticsResponse(
        transaction_type=transaction_type,
        total=grand_total,
        merchants=items,
    )


def get_spending_trends(
    db: Session,
    owner_id: int,
    granularity: str = "monthly",
    start_date: date | None = None,
    end_date: date | None = None,
) -> TrendsResponse:
    stmt = select(
        Transaction.transaction_date,
        Transaction.transaction_type,
        Transaction.amount,
    ).where(Transaction.owner_id == owner_id)
    stmt = _apply_date_filters(stmt, start_date, end_date)
    stmt = stmt.order_by(Transaction.transaction_date.asc())

    buckets: dict[str, dict[str, object]] = {}
    for txn_date, txn_type, amount in db.execute(stmt).all():
        if granularity == "daily":
            key = txn_date.isoformat()
            label = txn_date.strftime("%d %b")
        elif granularity == "weekly":
            monday = txn_date - timedelta(days=txn_date.weekday())
            key = monday.isoformat()
            label = f"Wk {monday.strftime('%d %b')}"
        else:
            key = f"{txn_date.year:04d}-{txn_date.month:02d}"
            label = txn_date.strftime("%b %Y")

        if key not in buckets:
            buckets[key] = {"label": label, "income": ZERO, "expenses": ZERO}
        amt = _to_decimal(amount)
        if txn_type == "income":
            buckets[key]["income"] = buckets[key]["income"] + amt  # type: ignore[operator]
        else:
            buckets[key]["expenses"] = buckets[key]["expenses"] + amt  # type: ignore[operator]

    points: list[TrendPoint] = []
    for key in sorted(buckets.keys()):
        income = _to_decimal(buckets[key]["income"])
        expenses = _to_decimal(buckets[key]["expenses"])
        points.append(
            TrendPoint(
                bucket=key,
                label=str(buckets[key]["label"]),
                income=income,
                expenses=expenses,
                net_cash_flow=(income - expenses).quantize(Decimal("0.01")),
            )
        )
    return TrendsResponse(granularity=granularity, points=points)


def get_period_comparison(
    db: Session,
    owner_id: int,
    p1_start: date,
    p1_end: date,
    p2_start: date,
    p2_end: date,
    p1_label: str | None = None,
    p2_label: str | None = None,
) -> ComparisonResponse:
    def _metrics(start: date, end: date, label: str) -> PeriodMetrics:
        inc, inc_cnt = get_total_income(db, owner_id, start, end)
        exp, exp_cnt = get_total_expenses(db, owner_id, start, end)
        refunds = _sum_by_category_subcat(db, owner_id, "Refund / Reversal", None, "income", start, end)
        return PeriodMetrics(
            label=label,
            start_date=start,
            end_date=end,
            income=inc,
            expenses=exp,
            refunds=refunds,
            net_cash_flow=(inc - exp).quantize(Decimal("0.01")),
            transaction_count=inc_cnt + exp_cnt,
        )

    m1 = _metrics(p1_start, p1_end, p1_label or f"{p1_start.isoformat()} to {p1_end.isoformat()}")
    m2 = _metrics(p2_start, p2_end, p2_label or f"{p2_start.isoformat()} to {p2_end.isoformat()}")

    exp_diff = (m2.expenses - m1.expenses).quantize(Decimal("0.01"))
    exp_pct = round(float((exp_diff / m1.expenses) * 100), 2) if m1.expenses > 0 else None
    inc_diff = (m2.income - m1.income).quantize(Decimal("0.01"))
    inc_pct = round(float((inc_diff / m1.income) * 100), 2) if m1.income > 0 else None

    return ComparisonResponse(
        period_1=m1,
        period_2=m2,
        expense_difference=exp_diff,
        expense_percent_change=exp_pct,
        income_difference=inc_diff,
        income_percent_change=inc_pct,
    )
