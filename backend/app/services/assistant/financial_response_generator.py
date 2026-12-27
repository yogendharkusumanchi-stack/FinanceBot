from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.services.assistant.financial_query_parser import ParsedFinancialQuery

SUPPORTED_EXAMPLES = [
    "How much did I spend this month?",
    "How much did I spend last month?",
    "How much did I spend on food?",
    "How much did I spend on groceries?",
    "How much did I spend on Swiggy?",
    "What are my top 5 spending categories?",
    "Which merchant received the most money?",
    "What was my highest expense?",
    "What is my average monthly spending?",
    "How much did I receive through refunds?",
    "Compare this month with last month.",
    "What is my monthly budget?",
    "Which categories are over budget?",
    "What are my recurring expenses?",
    "What payments are coming up?",
    "Show my expenses for the last 7 days.",
]

CASH_FLOW_DISCLAIMER = (
    "Note: This reflects recorded income minus recorded expenses in LedgerLens — "
    "not your actual bank balance or verified savings."
)


def format_inr(amount: Decimal | float | int | str) -> str:
    """Format monetary values using Indian Rupee grouping (e.g., ₹1,23,456.78)."""
    dec = Decimal(str(amount)).quantize(Decimal("0.01"))
    negative = dec < 0
    whole_str, frac_str = f"{abs(dec):.2f}".split(".")
    if len(whole_str) > 3:
        last_three = whole_str[-3:]
        rest = whole_str[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        formatted_whole = ",".join(groups) + "," + last_three
    else:
        formatted_whole = whole_str
    return f"{'-' if negative else ''}₹{formatted_whole}.{frac_str}"


def generate_response(
    parsed: ParsedFinancialQuery,
    data: dict[str, Any],
) -> tuple[str, str | None]:
    """Produce a clear, database-grounded answer and optional disclaimer."""
    period = parsed.period.label
    intent = parsed.intent

    if parsed.needs_clarification and parsed.clarification_message:
        return parsed.clarification_message, None

    if intent in {"budget_status", "budget_alerts_query"}:
        budgets = data.get("budgets", [])
        if intent == "budget_alerts_query" and not budgets:
            return "None of your active budgets are currently approaching or exceeding their limit.", None
        if data.get("category_filter") and not budgets:
            return f"You have not set an active budget for {data['category_filter']}.", None
        if not budgets:
            return "You have no active budgets yet. Create one on the Budgets page to track spending limits.", None
        if len(budgets) == 1:
            b = budgets[0]
            return (
                f"{b['category']}: Budget {format_inr(b['amount'])}, "
                f"Spent {format_inr(b['spent'])}, Remaining {format_inr(b['remaining'])} "
                f"({b['percent_consumed']}% used — status: {b['status']}).",
                None,
            )
        lines = [
            f"- {b['category']}: {format_inr(b['spent'])} / {format_inr(b['amount'])} ({b['percent_consumed']}%, remaining {format_inr(b['remaining'])}, {b['status']})"
            for b in budgets
        ]
        header = (
            f"Overall budget: {format_inr(data['total_spent'])} / {format_inr(data['total_budgeted'])} "
            f"(remaining {format_inr(data['total_remaining'])}, {data['overall_percent_consumed']}% used)."
        )
        return header + "\n" + "\n".join(lines), None

    if intent == "recurring_summary":
        items = data.get("items", [])
        if not items:
            return "No matching active recurring expenses were found. Run recurring detection on the Recurring Expenses page to scan your history.", None
        lines = [
            f"- {i['merchant']} ({i['category']}): {format_inr(i['typical_amount'])} {i['frequency']} — next due {i['next_expected_date']} ({i['reminder_status'].replace('_', ' ')})"
            for i in items
        ]
        return (
            f"Found {len(items)} recurring expense(s) (estimated monthly equivalent: {format_inr(data['estimated_monthly_total'])}):\n"
            + "\n".join(lines),
            None,
        )

    if intent == "export_report":
        s = data.get("start_date")
        e = data.get("end_date")
        period_note = f" for {s} to {e}" if s and e else ""
        return (
            f"You can download your CSV report{period_note} from the Exports page "
            "(using the authenticated GET /exports/transactions endpoint with optional date and category filters).",
            None,
        )

    if intent == "compare_periods":
        p1 = data["period_1"]
        p2 = data["period_2"]
        diff = Decimal(data["expense_difference"])
        pct = data.get("expense_percent_change")
        if diff > 0:
            trend = f"Difference: {format_inr(diff)}"
            if pct is not None:
                trend += f" ({abs(pct):.2f}% increase)."
            else:
                trend += " (no baseline spending in the earlier period)."
        elif diff < 0:
            trend = f"Difference: {format_inr(abs(diff))}"
            if pct is not None:
                trend += f" ({abs(pct):.2f}% decrease)."
            else:
                trend += "."
        else:
            trend = "Spending was unchanged between the two periods."
        answer = (
            f"{p1['label']} expenses: {format_inr(p1['expenses'])} (income: {format_inr(p1['income'])}).\n"
            f"{p2['label']} expenses: {format_inr(p2['expenses'])} (income: {format_inr(p2['income'])}).\n"
            f"{trend}"
        )
        return answer, CASH_FLOW_DISCLAIMER

    if intent == "refund_summary":
        cnt = int(data["transaction_count"])
        total = data["refund_total"]
        if cnt == 0:
            return f"No recorded refunds or reversals were found for {period}.", None
        return (
            f"You received {format_inr(total)} in recorded refunds and reversals during {period} "
            f"across {cnt} transaction{'s' if cnt != 1 else ''}. "
            "Refunds are tracked separately from ordinary income.",
            None,
        )

    if intent == "top_merchants":
        merchants = data.get("merchants", [])
        if not merchants:
            return f"No recorded merchant expenses were found for {period}.", None
        if len(merchants) == 1:
            m = merchants[0]
            return (
                f"Top merchant for {period}: {m['merchant']} with {format_inr(m['total'])} "
                f"across {m['transaction_count']} transaction{'s' if m['transaction_count'] != 1 else ''}.",
                None,
            )
        lines = [
            f"{idx}. {m['merchant']}: {format_inr(m['total'])} ({m['percentage']}% · {m['transaction_count']} txn{'s' if m['transaction_count'] != 1 else ''})"
            for idx, m in enumerate(merchants, start=1)
        ]
        return f"Top merchants by recorded expenses ({period}):\n" + "\n".join(lines), None

    if intent in {"top_category", "top_categories"}:
        cats = data.get("categories", [])
        if not cats:
            return f"No recorded expenses were found for {period}.", None
        if data.get("limit", 1) == 1:
            top = cats[0]
            return (
                f"Your highest spending category for {period} is {top['category']} "
                f"with {format_inr(top['total'])} across {top['transaction_count']} "
                f"transaction{'s' if top['transaction_count'] != 1 else ''} ({top['percentage']}% of total recorded expenses).",
                None,
            )
        lines = [
            f"{idx}. {c['category']}: {format_inr(c['total'])} ({c['percentage']}% · {c['transaction_count']} txn{'s' if c['transaction_count'] != 1 else ''})"
            for idx, c in enumerate(cats, start=1)
        ]
        return f"Top spending categories for {period}:\n" + "\n".join(lines), None

    if intent == "lowest_expense":
        txn = data.get("transaction")
        if txn is None:
            return f"No recorded expenses were found for {period}.", None
        place = txn.get("merchant") or txn["description"]
        return (
            f"Your lowest recorded expense for {period} was {format_inr(txn['amount'])} "
            f"at {place} ({txn['category']}) on {txn['transaction_date']}.",
            None,
        )

    if intent == "highest_expense":
        txns = data.get("transactions")
        if txns and len(txns) > 1:
            lines = [
                f"{idx}. {t.get('merchant') or t['description']}: {format_inr(t['amount'])} ({t['category']} · {t['transaction_date']})"
                for idx, t in enumerate(txns, start=1)
            ]
            return f"Top {len(txns)} recorded expenses for {period}:\n" + "\n".join(lines), None
        txn = data.get("transaction")
        if txn is None:
            return f"No recorded expenses were found for {period}.", None
        place = txn.get("merchant") or txn["description"]
        return (
            f"Your highest recorded expense for {period} was {format_inr(txn['amount'])} "
            f"at {place} ({txn['category']}) on {txn['transaction_date']}.",
            None,
        )

    if intent == "average_spending":
        cnt = int(data["transaction_count"])
        if cnt == 0:
            return f"No recorded expenses were found for {period} to calculate an average.", None
        return (
            f"For {period}, your average monthly spending is {format_inr(data['average_monthly_spending'])} "
            f"(across {data['months_counted']} active month{'s' if data['months_counted'] != 1 else ''}), "
            f"and your average expense transaction is {format_inr(data['average_transaction_amount'])} "
            f"across {cnt} transaction{'s' if cnt != 1 else ''}.",
            None,
        )

    if intent in {"weekly_breakdown", "daily_breakdown", "monthly_breakdown"}:
        points = data.get("points", [])
        if not points:
            return f"No transactions were found for {period}.", None
        title = {"weekly_breakdown": "Weekly", "daily_breakdown": "Daily", "monthly_breakdown": "Monthly"}[intent]
        lines = [
            f"- {p['label']}: Expenses {format_inr(p['expenses'])} | Income {format_inr(p['income'])}"
            for p in points
        ]
        return f"{title} summary ({period}):\n" + "\n".join(lines), None

    if intent == "merchant_spending":
        merchant = data["merchant"]
        cnt = int(data["transaction_count"])
        if cnt == 0:
            return f"You have no recorded expenses for {merchant} during {period}.", None
        return (
            f"You spent {format_inr(data['total'])} at {merchant} during {period} "
            f"across {cnt} transaction{'s' if cnt != 1 else ''}.",
            None,
        )

    if intent == "subcategory_spending":
        subcat = data["subcategory"]
        cnt = int(data["transaction_count"])
        verb = "received" if data["transaction_type"] == "income" else "spent"
        if cnt == 0:
            return f"You have no recorded {subcat} transactions for {period}.", None
        return (
            f"You {verb} {format_inr(data['total'])} on {subcat} ({data['category']}) during {period} "
            f"across {cnt} transaction{'s' if cnt != 1 else ''}.",
            None,
        )

    if intent == "category_spending":
        cat = data["category"]
        cnt = int(data["transaction_count"])
        verb = "received" if data["transaction_type"] == "income" else "spent"
        if cnt == 0:
            return f"You have no recorded {cat} {'income' if data['transaction_type'] == 'income' else 'expenses'} for {period}.", None
        return (
            f"You {verb} {format_inr(data['total'])} in {cat} during {period} "
            f"across {cnt} transaction{'s' if cnt != 1 else ''}.",
            None,
        )

    if intent == "transaction_history":
        txns = data.get("transactions", [])
        if not txns:
            return f"No matching transactions were found for {period}.", None
        lines = [
            f"- {t['transaction_date']}: {t.get('merchant') or t['description']} — {format_inr(t['amount'])} ({t['category']})"
            for t in txns
        ]
        total_str = format_inr(data.get("total", "0.00"))
        return f"Recorded transactions for {period} ({len(txns)} shown, total {total_str}):\n" + "\n".join(lines), None

    if intent == "total_income":
        cnt = int(data["transaction_count"])
        refund_total = Decimal(data.get("refund_total", "0.00"))
        base = (
            f"You received {format_inr(data['total_income'])} in recorded inflows during {period} "
            f"across {cnt} transaction{'s' if cnt != 1 else ''}."
        )
        if refund_total > 0:
            base += f" This includes {format_inr(refund_total)} in recorded refunds/reversals."
        return base, None

    if intent == "net_savings":
        income = Decimal(data["total_income"])
        expenses = Decimal(data["total_expenses"])
        net = Decimal(data["net_cash_flow"])
        if net >= 0:
            answer = (
                f"For {period}, your recorded income minus recorded expenses is "
                f"{format_inr(net)} (Income: {format_inr(income)}, Expenses: {format_inr(expenses)})."
            )
        else:
            answer = (
                f"For {period}, your recorded expenses exceeded recorded income by "
                f"{format_inr(abs(net))} (Income: {format_inr(income)}, Expenses: {format_inr(expenses)})."
            )
        return answer, CASH_FLOW_DISCLAIMER

    if intent == "total_expenses":
        cnt = int(data["transaction_count"])
        total = Decimal(data["total_expenses"])
        refund_total = Decimal(data.get("refund_total", "0.00"))
        answer = (
            f"You spent {format_inr(total)} in recorded expenses during {period} "
            f"across {cnt} transaction{'s' if cnt != 1 else ''}."
        )
        if refund_total > 0:
            answer += (
                f" Excluding {format_inr(refund_total)} in recorded refunds/reversals, "
                f"net spending is {format_inr(data['net_spending_after_refunds'])}."
            )
        return answer, None

    examples = "\n".join(f"- \"{ex}\"" for ex in SUPPORTED_EXAMPLES[:6])
    return (
        "I could not understand that question. Try asking one of the supported formats:\n" + examples,
        None,
    )
