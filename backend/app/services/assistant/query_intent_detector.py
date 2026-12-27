from __future__ import annotations

import re

from app.services.assistant.date_parser import PeriodRange
from app.services.assistant.entity_extractor import ExtractedEntities


def detect_intent(
    normalized: str,
    entities: ExtractedEntities,
    comparison: tuple[PeriodRange, PeriodRange] | None,
) -> str:
    """Deterministic rule-based intent detector."""
    # 0. Export / report requests
    if re.search(r"\b(export|download)\b.*\b(transactions?|csv|report|budgets?|expenses?|recurring)\b", normalized):
        return "export_report"
    if re.search(r"\bmonthly\s+spending\s+report\b", normalized):
        return "monthly_breakdown"

    # 0b. Budget intents
    if re.search(r"\b(budget|budgets|over budget|exceeding.*budget|budget remaining|remaining.*budget)\b", normalized):
        if re.search(r"\b(over budget|exceeded|exceeding|close to exceeding)\b", normalized):
            return "budget_alerts_query"
        return "budget_status"

    # 0c. Recurring expense intents
    if re.search(
        r"\b(recurring|overdue.*payments?|coming up|upcoming.*payments?|due soon)\b",
        normalized,
    ):
        return "recurring_summary"
    if re.search(r"\bsubscriptions?\b.*\bmonthly\b|\bmonthly\b.*\bsubscriptions?\b", normalized):
        return "recurring_summary"

    # 1. Period comparison
    if comparison is not None and re.search(
        r"\b(compare|comparison|vs|versus|difference|change)\b", normalized
    ):
        return "compare_periods"

    # 2. Refunds summary
    if re.search(r"\b(refund|refunds|reversal|reversals|chargeback|reimbursement)\b", normalized):
        return "refund_summary"

    # 3. Top merchants / highest-receiving merchant
    if re.search(
        r"\b(which|what|top)\s+(?:\d+\s+)?merchants?\b|\bmerchant\b.*\b(most|highest|top)\b|\bmost\s+money\b.*\bmerchant\b",
        normalized,
    ):
        return "top_merchants"

    # 4. Top N spending categories / highest spending category
    if re.search(r"\btop\s+(?:\d+\s+)?(?:spending\s+|expense\s+)?categories\b", normalized):
        return "top_categories"

    if re.search(
        r"\b(which|what)\s+category\b.*\b(highest|most|largest|top|biggest)\b"
        r"|\btop\s+(?:spending\s+)?category\b"
        r"|\bhighest\s+spending\s+category\b"
        r"|\bwhere\b.*\bspend(?:ing)?\b.*\bmost\b"
        r"|\bmost\s+of\s+my\s+money\b",
        normalized,
    ):
        return "top_category"

    # 5. Lowest transaction / expense
    if re.search(r"\blowest\b.*\b(expense|purchase|transaction|spend)\b|\bwhat was my lowest\b", normalized):
        return "lowest_expense"

    # 6. Highest transaction / expense (or top N expenses)
    if re.search(
        r"\bhighest\b.*\b(expense|purchase|transaction|spend|single)\b"
        r"|\bwhat was my highest\b"
        r"|\btop\s+\d+\s+(?:expenses?|transactions?)\b",
        normalized,
    ):
        return "highest_expense"

    # 7. Average spending
    if re.search(r"\baverage\b", normalized):
        return "average_spending"

    # 8. Granular breakdowns (weekly / daily / monthly)
    if re.search(r"\bweekly\b|\bweek by week\b", normalized):
        return "weekly_breakdown"
    if re.search(r"\bdaily\b|\bday by day\b", normalized):
        return "daily_breakdown"
    if re.search(
        r"\bmonthly\b.*\b(expense|expenses|spending|spend|breakdown|summary|trend)\b|\bmonth by month\b",
        normalized,
    ):
        return "monthly_breakdown"

    # 9. Net cash flow / savings
    if re.search(r"\b(save|saved|saving|savings|net cash flow|net balance|left over|remaining)\b", normalized):
        return "net_savings"

    # 10. Specific merchant spending
    if entities.merchant is not None:
        return "merchant_spending"

    # 11. Specific subcategory spending (e.g., groceries, investments, fuel)
    if entities.subcategory is not None:
        return "subcategory_spending"

    # 12. Specific category spending
    if entities.category is not None:
        return "category_spending"

    # 13. Transaction history (explicit list/show with amount filter or rolling window)
    if re.search(r"\b(show|list|display|history|recent)\b.*\b(transactions?|expenses?|payments?|purchases?)\b", normalized):
        if entities.min_amount is not None or entities.max_amount is not None or "history" in normalized or "recent" in normalized or "last 7 days" in normalized:
            return "transaction_history"

    # 14. Total income
    if re.search(r"\b(income|earn|earned|earning|earnings|salary|received|deposit)\b", normalized):
        return "total_income"

    # 15. Total expenses
    if re.search(
        r"\b(spend|spent|spending|expense|expenses|total|how much|outgoing|outflow|summary)\b",
        normalized,
    ):
        return "total_expenses"

    # 16. Pure follow-up pattern ("what about last month?", "and food?")
    if re.search(r"^(?:what about|how about|and for|and in|and|for)\b", normalized):
        return "follow_up"

    return "unknown"
