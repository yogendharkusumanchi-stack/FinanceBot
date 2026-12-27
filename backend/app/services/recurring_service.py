from __future__ import annotations

import calendar
import statistics
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.phase6 import RecurringExpense
from app.models.transaction import Transaction
from app.schemas.phase6 import RecurringDetectResponse, RecurringExpenseResponse
from app.services.assistant.date_parser import current_date_for_tz
from app.services.assistant.financial_response_generator import format_inr
from app.services.notification_service import create_notification_once

# Interval bounds (days) for recurring pattern classification
FREQUENCY_WINDOWS: list[tuple[str, int, int, int]] = [
    ("weekly", 5, 9, 7),
    ("monthly", 25, 35, 30),
    ("quarterly", 80, 100, 91),
    ("annual", 340, 390, 365),
]


def _add_frequency(d: date, frequency: str) -> date:
    if frequency == "weekly":
        return d + timedelta(days=7)
    if frequency == "monthly":
        month = d.month + 1
        year = d.year + (1 if month > 12 else 0)
        month = 1 if month > 12 else month
        day = min(d.day, calendar.monthrange(year, month)[1])
        return date(year, month, day)
    if frequency == "quarterly":
        month = d.month + 3
        year = d.year + ((month - 1) // 12)
        month = ((month - 1) % 12) + 1
        day = min(d.day, calendar.monthrange(year, month)[1])
        return date(year, month, day)
    # annual
    year = d.year + 1
    day = min(d.day, calendar.monthrange(year, d.month)[1])
    return date(year, d.month, day)


def _classify_interval(median_days: float) -> tuple[str, int] | None:
    for freq, low, high, ideal in FREQUENCY_WINDOWS:
        if low <= median_days <= high:
            return freq, ideal
    return None


def compute_reminder_status(
    rec: RecurringExpense,
    today: date,
    soon_window_days: int = 7,
) -> tuple[str, int]:
    days_until = (rec.next_expected_date - today).days
    if rec.status == "paused":
        return "paused", days_until
    if rec.status == "rejected":
        return "rejected", days_until
    if days_until < 0:
        return "overdue", days_until
    if days_until == 0:
        return "due_today", 0
    if days_until <= soon_window_days:
        return "due_soon", days_until
    if rec.next_expected_date.year == today.year and rec.next_expected_date.month == today.month:
        return "upcoming_this_month", days_until
    return "later", days_until


def to_recurring_response(
    rec: RecurringExpense,
    today: date,
    soon_window_days: int = 7,
) -> RecurringExpenseResponse:
    rem_status, days_until = compute_reminder_status(rec, today, soon_window_days)
    return RecurringExpenseResponse(
        id=rec.id,
        merchant=rec.merchant,
        category=rec.category,
        subcategory=rec.subcategory,
        typical_amount=Decimal(str(rec.typical_amount)).quantize(Decimal("0.01")),
        frequency=rec.frequency,
        last_payment_date=rec.last_payment_date,
        next_expected_date=rec.next_expected_date,
        observed_count=rec.observed_count,
        confidence=rec.confidence,
        status=rec.status,
        reminder_status=rem_status,
        days_until_due=days_until,
        notes=rec.notes,
        created_at=rec.created_at,
    )


def detect_recurring_expenses(
    db: Session,
    owner_id: int,
    tz_name: str | None = None,
    soon_window_days: int = 7,
) -> RecurringDetectResponse:
    """Analyze expense history for recurring payment patterns.

    - Requires at least 2 payments on distinct dates for the same normalized merchant.
    - Tolerates modest amount variance (e.g., variable electricity bills).
    - Never overwrites user-confirmed, paused, or rejected records.
    - Never creates financial transactions automatically.
    """
    today = current_date_for_tz(tz_name)
    txns = list(
        db.scalars(
            select(Transaction)
            .where(
                Transaction.owner_id == owner_id,
                Transaction.transaction_type == "expense",
                Transaction.merchant.is_not(None),
            )
            .order_by(Transaction.transaction_date.asc(), Transaction.id.asc())
        ).all()
    )

    groups: dict[str, list[Transaction]] = defaultdict(list)
    for t in txns:
        key = (t.merchant or "").strip().lower()
        if len(key) < 2:
            continue
        groups[key].append(t)

    newly_detected = 0
    updated_existing = 0
    touched: list[RecurringExpense] = []

    for _, rows in groups.items():
        # Need >= 2 distinct payment dates
        distinct_dates = sorted({r.transaction_date for r in rows})
        if len(distinct_dates) < 2:
            continue

        intervals = [(distinct_dates[i] - distinct_dates[i - 1]).days for i in range(1, len(distinct_dates))]
        intervals = [d for d in intervals if d > 0]
        if not intervals:
            continue

        med_interval = float(statistics.median(intervals))
        matched = _classify_interval(med_interval)
        if matched is None:
            continue
        frequency, ideal_days = matched

        amounts = [float(r.amount) for r in rows]
        med_amount = statistics.median(amounts)
        if med_amount <= 0:
            continue
        if len(amounts) >= 2:
            stdev_amt = statistics.pstdev(amounts)
            cv = stdev_amt / med_amount
        else:
            cv = 0.0

        # Reject extreme wild amount swings (CV > 0.60) as likely irregular shopping
        if cv > 0.60:
            continue

        # Explainable heuristic confidence indicator (not a fabricated ML probability)
        interval_deviation = abs(med_interval - ideal_days) / ideal_days
        score = 0.55
        if len(distinct_dates) >= 3:
            score += 0.15
        if cv <= 0.05:
            score += 0.20
        elif cv <= 0.20:
            score += 0.12
        if interval_deviation <= 0.12:
            score += 0.08
        confidence = round(min(0.95, max(0.45, score)), 2)

        latest = rows[-1]
        merchant_label = (latest.merchant or "Unknown").strip()[:200]
        typical_amt = Decimal(str(med_amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        last_date = distinct_dates[-1]
        next_date = _add_frequency(last_date, frequency)

        existing = db.scalar(
            select(RecurringExpense).where(
                RecurringExpense.owner_id == owner_id,
                RecurringExpense.merchant == merchant_label,
                RecurringExpense.frequency == frequency,
            )
        )
        if existing is not None:
            # Respect user's explicit decision on status (confirmed/paused/rejected)
            existing.last_payment_date = last_date
            existing.next_expected_date = next_date
            existing.typical_amount = typical_amt
            existing.observed_count = len(distinct_dates)
            existing.confidence = confidence
            existing.category = latest.category
            existing.subcategory = latest.subcategory
            db.add(existing)
            updated_existing += 1
            touched.append(existing)
        else:
            rec = RecurringExpense(
                owner_id=owner_id,
                merchant=merchant_label,
                category=latest.category,
                subcategory=latest.subcategory,
                typical_amount=typical_amt,
                frequency=frequency,
                last_payment_date=last_date,
                next_expected_date=next_date,
                observed_count=len(distinct_dates),
                confidence=confidence,
                status="detected",
            )
            db.add(rec)
            newly_detected += 1
            touched.append(rec)

    if newly_detected > 0 or updated_existing > 0:
        db.commit()
        for r in touched:
            db.refresh(r)

    # Sync upcoming reminders into notifications idempotently
    sync_recurring_reminders(db, owner_id, tz_name=tz_name, soon_window_days=soon_window_days)

    return RecurringDetectResponse(
        analyzed_transactions=len(txns),
        newly_detected=newly_detected,
        updated_existing=updated_existing,
        items=[to_recurring_response(r, today, soon_window_days) for r in touched],
    )


def sync_recurring_reminders(
    db: Session,
    owner_id: int,
    tz_name: str | None = None,
    soon_window_days: int = 7,
) -> int:
    today = current_date_for_tz(tz_name)
    active_recs = list(
        db.scalars(
            select(RecurringExpense).where(
                RecurringExpense.owner_id == owner_id,
                RecurringExpense.status.in_(["detected", "confirmed"]),
            )
        ).all()
    )
    created = 0
    for rec in active_recs:
        rem_status, days_until = compute_reminder_status(rec, today, soon_window_days)
        if rem_status not in {"overdue", "due_today", "due_soon"}:
            continue
        if rem_status == "overdue":
            title = f"Overdue recurring payment: {rec.merchant}"
            msg = f"Expected {format_inr(rec.typical_amount)} ({rec.frequency}) was due on {rec.next_expected_date.isoformat()}."
            severity = "warning"
        elif rem_status == "due_today":
            title = f"Payment due today: {rec.merchant}"
            msg = f"Expected {format_inr(rec.typical_amount)} ({rec.frequency}) is due today ({rec.next_expected_date.isoformat()})."
            severity = "warning"
        else:
            title = f"Upcoming payment in {days_until} day(s): {rec.merchant}"
            msg = f"Expected {format_inr(rec.typical_amount)} ({rec.frequency}) on {rec.next_expected_date.isoformat()}."
            severity = "info"

        notif = create_notification_once(
            db,
            owner_id=owner_id,
            notif_type="recurring_reminder",
            title=title,
            message=msg,
            dedupe_key=f"rec:{rec.id}:{rec.next_expected_date.isoformat()}:{rem_status}",
            category=rec.category,
            severity=severity,
            reference_type="recurring_expense",
            reference_id=rec.id,
        )
        if notif is not None:
            created += 1
    if created > 0:
        db.commit()
    return created
