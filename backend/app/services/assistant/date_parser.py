from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.config import settings
from app.services.text_preprocessing import get_spacy_nlp

MONTH_NAMES: dict[str, int] = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sept": 9,
    "sep": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}


@dataclass
class PeriodRange:
    label: str
    start_date: date | None
    end_date: date | None
    is_explicit: bool = True


def current_date_for_tz(tz_name: str | None = None) -> date:
    chosen = tz_name or settings.default_timezone
    try:
        tz = ZoneInfo(chosen)
    except (ZoneInfoNotFoundError, ValueError):
        tz = ZoneInfo(settings.default_timezone)
    return datetime.now(tz).date()


def month_bounds(year: int, month: int) -> tuple[date, date]:
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def week_bounds(ref_day: date, offset_weeks: int = 0) -> tuple[date, date]:
    """Return ISO week bounds (Monday..Sunday) with week offset."""
    monday = ref_day - timedelta(days=ref_day.weekday()) + timedelta(weeks=offset_weeks)
    sunday = monday + timedelta(days=6)
    return monday, sunday


def prev_month_bounds(today: date) -> PeriodRange:
    first_of_this = date(today.year, today.month, 1)
    last_of_prev = first_of_this - timedelta(days=1)
    start, end = month_bounds(last_of_prev.year, last_of_prev.month)
    return PeriodRange(label=start.strftime("%B %Y"), start_date=start, end_date=end)


def this_month_bounds(today: date) -> PeriodRange:
    start, end = month_bounds(today.year, today.month)
    return PeriodRange(label=start.strftime("%B %Y"), start_date=start, end_date=end)


def _parse_single_date(text: str) -> date | None:
    text = text.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def extract_named_months(normalized: str, today: date) -> list[PeriodRange]:
    """Find named months in order, attaching adjacent explicit years when present."""
    nlp = get_spacy_nlp()
    tokens = [t.text for t in nlp.make_doc(normalized)]
    found: list[tuple[int, int]] = []  # (month_num, year)

    for idx, tok in enumerate(tokens):
        if tok in MONTH_NAMES:
            month_num = MONTH_NAMES[tok]
            if idx + 1 < len(tokens) and re.fullmatch(r"20\d{2}", tokens[idx + 1]):
                year = int(tokens[idx + 1])
            elif idx > 0 and re.fullmatch(r"20\d{2}", tokens[idx - 1]):
                year = int(tokens[idx - 1])
            else:
                year = today.year - 1 if month_num > today.month else today.year
            found.append((month_num, year))

    periods: list[PeriodRange] = []
    seen: set[tuple[int, int]] = set()
    for month_num, year in found:
        if (year, month_num) in seen:
            continue
        seen.add((year, month_num))
        start, end = month_bounds(year, month_num)
        periods.append(PeriodRange(label=start.strftime("%B %Y"), start_date=start, end_date=end))
    return periods


def extract_comparison_periods(normalized: str, today: date) -> tuple[PeriodRange, PeriodRange] | None:
    """Detect two periods to compare (e.g., 'this month vs last month', 'November and December')."""
    if re.search(r"\bthis month\b.*\blast month\b|\bcurrent month\b.*\blast month\b", normalized):
        return this_month_bounds(today), prev_month_bounds(today)
    if re.search(r"\blast month\b.*\bthis month\b|\blast month\b.*\bcurrent month\b", normalized):
        return prev_month_bounds(today), this_month_bounds(today)
    if re.search(r"\bthis year\b.*\blast year\b", normalized):
        return (
            PeriodRange(str(today.year), date(today.year, 1, 1), date(today.year, 12, 31)),
            PeriodRange(str(today.year - 1), date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)),
        )
    if re.search(r"\blast year\b.*\bthis year\b", normalized):
        return (
            PeriodRange(str(today.year - 1), date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)),
            PeriodRange(str(today.year), date(today.year, 1, 1), date(today.year, 12, 31)),
        )
    named = extract_named_months(normalized, today)
    if len(named) >= 2:
        return named[0], named[1]
    return None


def extract_period(normalized: str, today: date) -> PeriodRange:
    """Extract a single validated date range from a normalized question."""
    # Explicit date range: "from 2026-12-01 to 2026-12-15" or "between 2026-11-01 and 2026-11-30"
    range_match = re.search(
        r"\b(?:from|between)\s+(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})\s+(?:to|and|through|until)\s+(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})\b",
        normalized,
    )
    if range_match:
        d1 = _parse_single_date(range_match.group(1))
        d2 = _parse_single_date(range_match.group(2))
        if d1 and d2:
            if d1 > d2:
                d1, d2 = d2, d1
            return PeriodRange(label=f"{d1.isoformat()} to {d2.isoformat()}", start_date=d1, end_date=d2)

    # Single explicit date: "on 2026-12-23"
    single_date_match = re.search(r"\b(\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})\b", normalized)
    if single_date_match:
        d = _parse_single_date(single_date_match.group(1))
        if d:
            return PeriodRange(label=d.isoformat(), start_date=d, end_date=d)

    # Rolling windows: "last 7 days", "last 30 days", "last 14 days"
    days_match = re.search(r"\blast\s+(\d{1,3})\s+days?\b", normalized)
    if days_match:
        n = max(1, min(365, int(days_match.group(1))))
        start = today - timedelta(days=n - 1)
        return PeriodRange(label=f"last {n} days", start_date=start, end_date=today)

    if re.search(r"\byesterday\b", normalized):
        yday = today - timedelta(days=1)
        return PeriodRange(label=f"yesterday ({yday.isoformat()})", start_date=yday, end_date=yday)

    if re.search(r"\btoday\b", normalized):
        return PeriodRange(label=f"today ({today.isoformat()})", start_date=today, end_date=today)

    if re.search(r"\blast week\b", normalized):
        start, end = week_bounds(today, offset_weeks=-1)
        return PeriodRange(label=f"last week ({start.isoformat()} to {end.isoformat()})", start_date=start, end_date=end)

    if re.search(r"\bthis week\b|\bcurrent week\b", normalized):
        start, end = week_bounds(today, offset_weeks=0)
        return PeriodRange(label=f"this week ({start.isoformat()} to {end.isoformat()})", start_date=start, end_date=end)

    if re.search(r"\blast month\b", normalized):
        return prev_month_bounds(today)

    if re.search(r"\bthis month\b|\bcurrent month\b", normalized):
        return this_month_bounds(today)

    if re.search(r"\blast year\b", normalized):
        yr = today.year - 1
        return PeriodRange(label=str(yr), start_date=date(yr, 1, 1), end_date=date(yr, 12, 31))

    if re.search(r"\bthis year\b|\bcurrent year\b|\bytd\b|\byear to date\b", normalized):
        return PeriodRange(label=str(today.year), start_date=date(today.year, 1, 1), end_date=date(today.year, 12, 31))

    named = extract_named_months(normalized, today)
    if named:
        return named[0]

    year_only = re.search(r"\b(20\d{2})\b", normalized)
    if year_only:
        yr = int(year_only.group(1))
        return PeriodRange(label=str(yr), start_date=date(yr, 1, 1), end_date=date(yr, 12, 31))

    return PeriodRange(
        label="all recorded time",
        start_date=None,
        end_date=None,
        is_explicit=False,
    )
