"""Parameterized SQLAlchemy query executor for the financial assistant.

SECURITY GUARANTEE:
No arbitrary SQL is ever constructed or executed from natural-language input.
All database operations are predefined, typed SQLAlchemy queries strictly scoped
to `owner_id`.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.core.constants import INCOME_CATEGORIES
from app.models.phase6 import RecurringExpense
from app.models.transaction import Transaction
from app.services import analytics_service, budget_service, recurring_service
from app.services.assistant.date_parser import current_date_for_tz
from app.services.assistant.financial_query_parser import ParsedFinancialQuery


def _apply_filters(stmt, start_date, end_date):
    if start_date is not None:
        stmt = stmt.where(Transaction.transaction_date >= start_date)
    if end_date is not None:
        stmt = stmt.where(Transaction.transaction_date <= end_date)
    return stmt


def re_has_upcoming(normalized: str) -> bool:
    return any(p in normalized for p in ("coming up", "upcoming", "due soon", "due today"))


def execute_financial_query(
    parsed: ParsedFinancialQuery,
    owner_id: int,
    db: Session,
) -> dict[str, Any]:
    start = parsed.period.start_date
    end = parsed.period.end_date
    intent = parsed.intent

    if intent in {"budget_status", "budget_alerts_query"}:
        summary = budget_service.get_budgets_summary(db, owner_id, active_only=True)
        matched = summary.budgets
        if parsed.entities.category:
            matched = [
                b for b in matched if (b.category or "").lower() == parsed.entities.category.lower()
            ]
        elif intent == "budget_alerts_query":
            matched = [b for b in matched if b.status in {"warning", "exceeded"}]
        return {
            "total_budgeted": str(summary.total_budgeted),
            "total_spent": str(summary.total_spent),
            "total_remaining": str(summary.total_remaining),
            "overall_percent_consumed": summary.overall_percent_consumed,
            "category_filter": parsed.entities.category,
            "budgets": [
                {
                    "scope": b.scope,
                    "category": b.category or "Overall Monthly Budget",
                    "subcategory": b.subcategory,
                    "amount": str(b.amount),
                    "spent": str(b.spent),
                    "remaining": str(b.remaining),
                    "percent_consumed": b.percent_consumed,
                    "status": b.status,
                }
                for b in matched
            ],
        }

    if intent == "recurring_summary":
        today = current_date_for_tz(parsed.timezone_name)
        rows = list(
            db.scalars(
                select(RecurringExpense)
                .where(
                    RecurringExpense.owner_id == owner_id,
                    RecurringExpense.status.in_(["detected", "confirmed"]),
                )
                .order_by(RecurringExpense.next_expected_date.asc())
            ).all()
        )
        items = [recurring_service.to_recurring_response(r, today) for r in rows]
        if "overdue" in parsed.normalized:
            items = [i for i in items if i.reminder_status == "overdue"]
        elif re_has_upcoming(parsed.normalized):
            items = [i for i in items if i.reminder_status in {"overdue", "due_today", "due_soon", "upcoming_this_month"}]
        elif "subscription" in parsed.normalized:
            items = [i for i in items if i.category == "Subscriptions"]
        monthly_est = sum(
            (
                i.typical_amount
                if i.frequency == "monthly"
                else (
                    i.typical_amount * 4
                    if i.frequency == "weekly"
                    else (i.typical_amount / 3 if i.frequency == "quarterly" else i.typical_amount / 12)
                )
                for i in items
            ),
            Decimal("0.00"),
        ).quantize(Decimal("0.01"))
        return {
            "count": len(items),
            "estimated_monthly_total": str(monthly_est),
            "items": [
                {
                    "merchant": i.merchant,
                    "category": i.category,
                    "typical_amount": str(i.typical_amount),
                    "frequency": i.frequency,
                    "next_expected_date": i.next_expected_date.isoformat(),
                    "status": i.status,
                    "reminder_status": i.reminder_status,
                }
                for i in items
            ],
        }

    if intent == "export_report":
        return {
            "export_url": "/exports/transactions",
            "start_date": start.isoformat() if start else None,
            "end_date": end.isoformat() if end else None,
        }

    if intent == "compare_periods" and parsed.comparison is not None:
        p1, p2 = parsed.comparison
        inc1, exp1, net1 = analytics_service.get_net_cash_flow(db, owner_id, p1.start_date, p1.end_date)
        inc2, exp2, net2 = analytics_service.get_net_cash_flow(db, owner_id, p2.start_date, p2.end_date)
        exp_diff = (exp2 - exp1).quantize(Decimal("0.01"))
        pct_change = round(float((exp_diff / exp1) * 100), 2) if exp1 > 0 else None
        return {
            "period_1": {"label": p1.label, "income": str(inc1), "expenses": str(exp1), "net_cash_flow": str(net1)},
            "period_2": {"label": p2.label, "income": str(inc2), "expenses": str(exp2), "net_cash_flow": str(net2)},
            "expense_difference": str(exp_diff),
            "expense_percent_change": pct_change,
        }

    if intent == "refund_summary":
        total, count, txns = analytics_service.get_category_spending(
            db, owner_id, "Refund / Reversal", start, end, transaction_type="income"
        )
        return {
            "refund_total": str(total),
            "transaction_count": count,
            "recent_transactions": [
                {
                    "id": t.id,
                    "description": t.description,
                    "merchant": t.merchant,
                    "subcategory": t.subcategory,
                    "amount": str(t.amount),
                    "transaction_date": t.transaction_date.isoformat(),
                }
                for t in txns[:5]
            ],
        }

    if intent == "top_merchants":
        limit = parsed.entities.limit or 5
        merchants = analytics_service.get_merchant_breakdown(db, owner_id, "expense", start, end, limit=limit)
        return {
            "limit": limit,
            "total": str(merchants.total),
            "merchants": [
                {
                    "merchant": m.merchant,
                    "total": str(m.total),
                    "transaction_count": m.transaction_count,
                    "percentage": m.percentage,
                }
                for m in merchants.merchants
            ],
        }

    if intent in {"top_category", "top_categories"}:
        limit = parsed.entities.limit or (5 if intent == "top_categories" else 1)
        breakdown = analytics_service.get_category_breakdown(db, owner_id, "expense", start, end)
        top_items = breakdown.categories[:limit]
        first = top_items[0] if top_items else None
        return {
            "limit": limit,
            "top_category": first.category if first else None,
            "total": str(first.total) if first else "0.00",
            "transaction_count": first.transaction_count if first else 0,
            "percentage": first.percentage if first else 0.0,
            "categories": [
                {
                    "category": c.category,
                    "total": str(c.total),
                    "transaction_count": c.transaction_count,
                    "percentage": c.percentage,
                }
                for c in top_items
            ],
        }

    if intent == "lowest_expense":
        lowest = analytics_service.get_lowest_expense(db, owner_id, start, end)
        if lowest is None:
            return {"transaction": None}
        return {
            "transaction": {
                "id": lowest.id,
                "description": lowest.description,
                "merchant": lowest.merchant,
                "category": lowest.category,
                "subcategory": lowest.subcategory,
                "amount": str(lowest.amount),
                "transaction_date": lowest.transaction_date.isoformat(),
            }
        }

    if intent == "highest_expense":
        limit = parsed.entities.limit or 1
        if limit > 1:
            stmt = _apply_filters(
                select(Transaction)
                .where(Transaction.owner_id == owner_id, Transaction.transaction_type == "expense")
                .order_by(Transaction.amount.desc(), Transaction.transaction_date.desc())
                .limit(limit),
                start,
                end,
            )
            rows = list(db.scalars(stmt).all())
            return {
                "limit": limit,
                "transaction": (
                    {
                        "id": rows[0].id,
                        "description": rows[0].description,
                        "merchant": rows[0].merchant,
                        "category": rows[0].category,
                        "amount": str(rows[0].amount),
                        "transaction_date": rows[0].transaction_date.isoformat(),
                    }
                    if rows
                    else None
                ),
                "transactions": [
                    {
                        "id": t.id,
                        "description": t.description,
                        "merchant": t.merchant,
                        "category": t.category,
                        "amount": str(t.amount),
                        "transaction_date": t.transaction_date.isoformat(),
                    }
                    for t in rows
                ],
            }

        highest = analytics_service.get_highest_expense(db, owner_id, start, end)
        if highest is None:
            return {"transaction": None}
        return {
            "transaction": {
                "id": highest.id,
                "description": highest.description,
                "merchant": highest.merchant,
                "category": highest.category,
                "subcategory": highest.subcategory,
                "amount": str(highest.amount),
                "transaction_date": highest.transaction_date.isoformat(),
            }
        }

    if intent == "average_spending":
        monthly = analytics_service.get_monthly_spending(db, owner_id, start, end)
        stmt = _apply_filters(
            select(func.coalesce(func.avg(Transaction.amount), 0), func.count(Transaction.id)).where(
                Transaction.owner_id == owner_id,
                Transaction.transaction_type == "expense",
            ),
            start,
            end,
        )
        avg_txn, txn_count = db.execute(stmt).one()
        avg_txn_dec = Decimal(str(avg_txn or 0)).quantize(Decimal("0.01"))
        expense_months = [m.expenses for m in monthly.months if m.expenses > 0]
        avg_monthly = (
            (sum(expense_months, Decimal("0.00")) / len(expense_months)).quantize(Decimal("0.01"))
            if expense_months
            else Decimal("0.00")
        )
        return {
            "average_monthly_spending": str(avg_monthly),
            "months_counted": len(expense_months),
            "average_transaction_amount": str(avg_txn_dec),
            "transaction_count": int(txn_count or 0),
        }

    if intent in {"weekly_breakdown", "daily_breakdown", "monthly_breakdown"}:
        gran = {"weekly_breakdown": "weekly", "daily_breakdown": "daily", "monthly_breakdown": "monthly"}[intent]
        trends = analytics_service.get_spending_trends(db, owner_id, granularity=gran, start_date=start, end_date=end)
        return {
            "granularity": gran,
            "months": [
                {
                    "month": p.bucket,
                    "label": p.label,
                    "income": str(p.income),
                    "expenses": str(p.expenses),
                    "net_cash_flow": str(p.net_cash_flow),
                }
                for p in trends.points
            ],
            "points": [
                {
                    "bucket": p.bucket,
                    "label": p.label,
                    "income": str(p.income),
                    "expenses": str(p.expenses),
                    "net_cash_flow": str(p.net_cash_flow),
                }
                for p in trends.points
            ],
        }

    if intent == "merchant_spending" and parsed.entities.merchant:
        merchant_name = parsed.entities.merchant
        pattern = f"%{merchant_name.lower()}%"
        conditions = [
            Transaction.owner_id == owner_id,
            Transaction.transaction_type == "expense",
            (func.lower(Transaction.merchant).like(pattern) | func.lower(Transaction.description).like(pattern)),
        ]
        stmt = _apply_filters(
            select(Transaction).where(and_(*conditions)).order_by(Transaction.transaction_date.desc()),
            start,
            end,
        )
        rows = list(db.scalars(stmt).all())
        total = sum((Decimal(str(r.amount)).quantize(Decimal("0.01")) for r in rows), Decimal("0.00"))
        return {
            "merchant": merchant_name,
            "total": str(total),
            "transaction_count": len(rows),
            "recent_transactions": [
                {
                    "id": t.id,
                    "description": t.description,
                    "category": t.category,
                    "subcategory": t.subcategory,
                    "amount": str(t.amount),
                    "transaction_date": t.transaction_date.isoformat(),
                }
                for t in rows[:5]
            ],
        }

    if intent == "subcategory_spending" and parsed.entities.subcategory:
        subcat = parsed.entities.subcategory
        txn_type = "income" if (parsed.entities.category in INCOME_CATEGORIES) else "expense"
        stmt = _apply_filters(
            select(Transaction)
            .where(
                Transaction.owner_id == owner_id,
                Transaction.transaction_type == txn_type,
                func.lower(Transaction.subcategory) == subcat.lower(),
            )
            .order_by(Transaction.transaction_date.desc()),
            start,
            end,
        )
        rows = list(db.scalars(stmt).all())
        total = sum((Decimal(str(r.amount)).quantize(Decimal("0.01")) for r in rows), Decimal("0.00"))
        return {
            "category": parsed.entities.category,
            "subcategory": subcat,
            "transaction_type": txn_type,
            "total": str(total),
            "transaction_count": len(rows),
            "recent_transactions": [
                {
                    "id": t.id,
                    "description": t.description,
                    "merchant": t.merchant,
                    "amount": str(t.amount),
                    "transaction_date": t.transaction_date.isoformat(),
                }
                for t in rows[:5]
            ],
        }

    if intent == "category_spending" and parsed.entities.category:
        category = parsed.entities.category
        txn_type = "income" if category in INCOME_CATEGORIES else "expense"
        total, count, txns = analytics_service.get_category_spending(
            db, owner_id, category, start, end, transaction_type=txn_type
        )
        return {
            "category": category,
            "transaction_type": txn_type,
            "total": str(total),
            "transaction_count": count,
            "recent_transactions": [
                {
                    "id": t.id,
                    "description": t.description,
                    "merchant": t.merchant,
                    "subcategory": t.subcategory,
                    "amount": str(t.amount),
                    "transaction_date": t.transaction_date.isoformat(),
                }
                for t in txns[:5]
            ],
        }

    if intent == "transaction_history":
        limit = parsed.entities.limit or 10
        conditions = [Transaction.owner_id == owner_id]
        if parsed.entities.transaction_type:
            conditions.append(Transaction.transaction_type == parsed.entities.transaction_type)
        if parsed.entities.min_amount is not None:
            conditions.append(Transaction.amount >= parsed.entities.min_amount)
        if parsed.entities.max_amount is not None:
            conditions.append(Transaction.amount <= parsed.entities.max_amount)
        stmt = _apply_filters(
            select(Transaction)
            .where(*conditions)
            .order_by(Transaction.transaction_date.desc(), Transaction.id.desc())
            .limit(limit),
            start,
            end,
        )
        rows = list(db.scalars(stmt).all())
        total = sum((Decimal(str(r.amount)).quantize(Decimal("0.01")) for r in rows), Decimal("0.00"))
        return {
            "transaction_count": len(rows),
            "total": str(total),
            "transactions": [
                {
                    "id": t.id,
                    "description": t.description,
                    "merchant": t.merchant,
                    "category": t.category,
                    "transaction_type": t.transaction_type,
                    "amount": str(t.amount),
                    "transaction_date": t.transaction_date.isoformat(),
                }
                for t in rows
            ],
        }

    if intent == "total_income":
        total, count = analytics_service.get_total_income(db, owner_id, start, end)
        refund_total, refund_count, _ = analytics_service.get_category_spending(
            db, owner_id, "Refund / Reversal", start, end, transaction_type="income"
        )
        return {
            "total_income": str(total),
            "transaction_count": count,
            "refund_total": str(refund_total),
            "refund_count": refund_count,
        }

    if intent == "net_savings":
        income, expenses, net = analytics_service.get_net_cash_flow(db, owner_id, start, end)
        refund_total, _, _ = analytics_service.get_category_spending(
            db, owner_id, "Refund / Reversal", start, end, transaction_type="income"
        )
        return {
            "total_income": str(income),
            "total_expenses": str(expenses),
            "refund_total": str(refund_total),
            "net_cash_flow": str(net),
        }

    if intent == "total_expenses":
        total, count = analytics_service.get_total_expenses(db, owner_id, start, end)
        refund_total, refund_count, _ = analytics_service.get_category_spending(
            db, owner_id, "Refund / Reversal", start, end, transaction_type="income"
        )
        net_after_refunds = max(Decimal("0.00"), total - refund_total).quantize(Decimal("0.01"))
        return {
            "total_expenses": str(total),
            "transaction_count": count,
            "refund_total": str(refund_total),
            "refund_count": refund_count,
            "net_spending_after_refunds": str(net_after_refunds),
        }

    return {}
