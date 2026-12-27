from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.orm import Session

from app.models.phase6 import Budget, BudgetAlert
from app.models.transaction import Transaction
from app.schemas.phase6 import BudgetProgressResponse, BudgetSummaryResponse
from app.services.assistant.date_parser import current_date_for_tz
from app.services.assistant.financial_response_generator import format_inr
from app.services.notification_service import create_notification_once

ZERO = Decimal("0.00")


def _to_dec(val: object) -> Decimal:
    if val is None:
        return ZERO
    return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _parse_thresholds(raw: str) -> list[int]:
    try:
        vals = sorted({int(p.strip()) for p in raw.split(",") if p.strip().isdigit()})
        return [v for v in vals if 1 <= v <= 200] or [50, 75, 90, 100]
    except Exception:
        return [50, 75, 90, 100]


def find_duplicate_active_budget(
    db: Session,
    owner_id: int,
    scope: str,
    category: str | None,
    subcategory: str | None,
    start_date: date,
    end_date: date,
    exclude_id: int | None = None,
) -> Budget | None:
    conditions = [
        Budget.owner_id == owner_id,
        Budget.is_active.is_(True),
        Budget.scope == scope,
        Budget.start_date <= end_date,
        Budget.end_date >= start_date,
    ]
    if scope == "category":
        conditions.append(func.lower(Budget.category) == (category or "").lower())
    elif scope == "subcategory":
        conditions.append(func.lower(Budget.category) == (category or "").lower())
        conditions.append(func.lower(Budget.subcategory) == (subcategory or "").lower())
    if exclude_id is not None:
        conditions.append(Budget.id != exclude_id)
    return db.scalars(select(Budget).where(and_(*conditions))).first()


def calculate_budget_spent(db: Session, budget: Budget) -> Decimal:
    """Calculate actual spending for a budget period.

    Excludes income, investments, and generic transfers. Subtracts matching
    Refund / Reversal income entries so net spending matches Phase 5 semantics.
    """
    exp_cond = [
        Transaction.owner_id == budget.owner_id,
        Transaction.transaction_type == "expense",
        Transaction.transaction_date >= budget.start_date,
        Transaction.transaction_date <= budget.end_date,
        # Exclude investments and internal transfers from ordinary budget spend
        or_(Transaction.subcategory.is_(None), func.lower(Transaction.subcategory) != "investments"),
        func.lower(Transaction.categorization_source) != "transfer_pattern",
    ]
    if budget.scope == "category" and budget.category:
        exp_cond.append(func.lower(Transaction.category) == budget.category.lower())
    elif budget.scope == "subcategory" and budget.category and budget.subcategory:
        exp_cond.append(func.lower(Transaction.category) == budget.category.lower())
        exp_cond.append(func.lower(Transaction.subcategory) == budget.subcategory.lower())

    raw_exp = _to_dec(
        db.scalar(select(func.coalesce(func.sum(Transaction.amount), 0)).where(*exp_cond))
    )

    # Deduct refunds/reversals from overall budget spending
    refunds = ZERO
    if budget.scope == "overall":
        refunds = _to_dec(
            db.scalar(
                select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                    Transaction.owner_id == budget.owner_id,
                    Transaction.transaction_type == "income",
                    Transaction.category == "Refund / Reversal",
                    Transaction.transaction_date >= budget.start_date,
                    Transaction.transaction_date <= budget.end_date,
                )
            )
        )

    return max(ZERO, (raw_exp - refunds).quantize(Decimal("0.01")))


def _budget_label(budget: Budget) -> str:
    if budget.scope == "overall":
        return "Overall Monthly Budget"
    if budget.scope == "subcategory" and budget.subcategory:
        return f"{budget.category} / {budget.subcategory}"
    return budget.category or "Budget"


def evaluate_budget_alerts(
    db: Session,
    budget: Budget,
    spent: Decimal,
    percent: float,
) -> list[BudgetAlert]:
    """Generate idempotent threshold alerts (50/75/90/100 and >100 exceeded)."""
    if not budget.is_active:
        return []

    thresholds = _parse_thresholds(budget.alert_thresholds)
    triggered_now: list[BudgetAlert] = []
    label = _budget_label(budget)

    existing_thresholds = {
        int(row[0])
        for row in db.execute(
            select(BudgetAlert.threshold_percent).where(
                BudgetAlert.budget_id == budget.id,
                BudgetAlert.period_start == budget.start_date,
                BudgetAlert.period_end == budget.end_date,
            )
        ).all()
    }

    candidates = [t for t in thresholds if percent >= t]
    if percent > 100.0:
        candidates.append(101)  # Explicit "exceeded" alert code

    for thr in candidates:
        if thr in existing_thresholds:
            continue
        is_exceeded = thr == 101
        if is_exceeded:
            title = f"Budget exceeded: {label}"
            msg = (
                f"You have spent {format_inr(spent)} against your {format_inr(budget.amount)} "
                f"budget ({percent:.1f}% consumed)."
            )
            severity = "danger"
        else:
            title = f"Budget {thr}% reached: {label}"
            msg = (
                f"Spending reached {percent:.1f}% ({format_inr(spent)} of {format_inr(budget.amount)}) "
                f"for {budget.start_date.isoformat()} to {budget.end_date.isoformat()}."
            )
            severity = "danger" if thr >= 100 else ("warning" if thr >= 75 else "info")

        alert = BudgetAlert(
            owner_id=budget.owner_id,
            budget_id=budget.id,
            period_start=budget.start_date,
            period_end=budget.end_date,
            threshold_percent=thr,
            amount_spent=spent,
            budget_amount=budget.amount,
            percent_consumed=round(percent, 1),
            title=title[:200],
            message=msg[:400],
            category=budget.category,
            is_read=False,
        )
        db.add(alert)
        db.flush()

        create_notification_once(
            db,
            owner_id=budget.owner_id,
            notif_type="budget_alert",
            title=title,
            message=msg,
            dedupe_key=f"budget:{budget.id}:{budget.start_date}:{budget.end_date}:thr:{thr}",
            category=budget.category,
            severity=severity,
            reference_type="budget_alert",
            reference_id=alert.id,
        )
        triggered_now.append(alert)

    if triggered_now:
        db.commit()
    return triggered_now


def build_budget_progress(
    db: Session,
    budget: Budget,
    tz_name: str | None = None,
    generate_alerts: bool = True,
) -> BudgetProgressResponse:
    today = current_date_for_tz(tz_name)
    spent = calculate_budget_spent(db, budget)
    amount = _to_dec(budget.amount)
    remaining = (amount - spent).quantize(Decimal("0.01"))
    pct = float((spent / amount) * 100) if amount > 0 else 0.0

    total_days = max(1, (budget.end_date - budget.start_date).days + 1)
    if today < budget.start_date:
        days_remaining = total_days
        elapsed_days = 0
    elif today > budget.end_date:
        days_remaining = 0
        elapsed_days = total_days
    else:
        days_remaining = (budget.end_date - today).days + 1
        elapsed_days = max(1, (today - budget.start_date).days + 1)

    if elapsed_days > 0:
        projected = ((spent / Decimal(elapsed_days)) * Decimal(total_days)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    else:
        projected = ZERO

    if pct >= 100.0 or spent > amount:
        status_label = "exceeded"
    elif pct >= 75.0:
        status_label = "warning"
    else:
        status_label = "normal"

    if generate_alerts:
        evaluate_budget_alerts(db, budget, spent, pct)

    return BudgetProgressResponse(
        id=budget.id,
        owner_id=budget.owner_id,
        scope=budget.scope,
        category=budget.category,
        subcategory=budget.subcategory,
        amount=amount,
        period_type=budget.period_type,
        start_date=budget.start_date,
        end_date=budget.end_date,
        is_recurring=budget.is_recurring,
        alert_thresholds=_parse_thresholds(budget.alert_thresholds),
        description=budget.description,
        is_active=budget.is_active,
        spent=spent,
        remaining=remaining,
        percent_consumed=round(pct, 1),
        days_remaining=days_remaining,
        projected_spending=projected,
        status=status_label,
        created_at=budget.created_at,
    )


def get_budgets_summary(
    db: Session,
    owner_id: int,
    tz_name: str | None = None,
    active_only: bool = True,
) -> BudgetSummaryResponse:
    cond = [Budget.owner_id == owner_id]
    if active_only:
        cond.append(Budget.is_active.is_(True))
    budgets = list(
        db.scalars(
            select(Budget).where(*cond).order_by(Budget.scope.asc(), Budget.start_date.desc())
        ).all()
    )
    items = [build_budget_progress(db, b, tz_name=tz_name, generate_alerts=True) for b in budgets]

    # Avoid double-counting when an "overall" budget exists alongside category budgets
    overall_items = [i for i in items if i.scope == "overall" and i.is_active]
    if overall_items:
        total_budgeted = sum((i.amount for i in overall_items), ZERO)
        total_spent = sum((i.spent for i in overall_items), ZERO)
    else:
        total_budgeted = sum((i.amount for i in items if i.is_active), ZERO)
        total_spent = sum((i.spent for i in items if i.is_active), ZERO)

    total_remaining = (total_budgeted - total_spent).quantize(Decimal("0.01"))
    overall_pct = float((total_spent / total_budgeted) * 100) if total_budgeted > 0 else 0.0
    warning_count = sum(1 for i in items if i.status == "warning")
    exceeded_count = sum(1 for i in items if i.status == "exceeded")
    unread_alerts = int(
        db.scalar(
            select(func.count(BudgetAlert.id)).where(
                BudgetAlert.owner_id == owner_id,
                BudgetAlert.is_read.is_(False),
            )
        )
        or 0
    )

    return BudgetSummaryResponse(
        total_budgeted=total_budgeted,
        total_spent=total_spent,
        total_remaining=total_remaining,
        overall_percent_consumed=round(overall_pct, 1),
        active_budget_count=sum(1 for i in items if i.is_active),
        warning_count=warning_count,
        exceeded_count=exceeded_count,
        unread_alert_count=unread_alerts,
        budgets=items,
    )


def reset_budget_alerts(db: Session, owner_id: int, budget_id: int) -> None:
    db.execute(
        delete(BudgetAlert).where(
            BudgetAlert.owner_id == owner_id,
            BudgetAlert.budget_id == budget_id,
        )
    )
    db.commit()
