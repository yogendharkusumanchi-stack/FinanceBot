from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.transaction import Transaction
from app.models.user import User
from app.services.assistant_service import (
    answer_financial_question,
    classify_intent,
    extract_category,
    extract_named_months,
    extract_period,
    format_inr,
)


def _seed_sample_transactions(db: Session, user_id: int) -> None:
    rows = [
        # November 2026
        Transaction(
            owner_id=user_id,
            transaction_date=date(2026, 11, 1),
            description="November Salary",
            amount="70000.00",
            transaction_type="income",
            category="Salary",
            confidence=1.0,
            categorization_source="manual",
        ),
        Transaction(
            owner_id=user_id,
            transaction_date=date(2026, 11, 5),
            description="Nov Rent",
            amount="18000.00",
            transaction_type="expense",
            category="Rent",
            confidence=1.0,
            categorization_source="manual",
        ),
        Transaction(
            owner_id=user_id,
            transaction_date=date(2026, 11, 12),
            description="Swiggy dinner",
            amount="1500.00",
            transaction_type="expense",
            category="Food and Dining",
            confidence=0.95,
            categorization_source="merchant_rule",
        ),
        # December 2026
        Transaction(
            owner_id=user_id,
            transaction_date=date(2026, 12, 1),
            description="December Salary",
            amount="75000.00",
            transaction_type="income",
            category="Salary",
            confidence=1.0,
            categorization_source="manual",
        ),
        Transaction(
            owner_id=user_id,
            transaction_date=date(2026, 12, 5),
            description="Dec Rent",
            amount="18000.00",
            transaction_type="expense",
            category="Rent",
            confidence=1.0,
            categorization_source="manual",
        ),
        Transaction(
            owner_id=user_id,
            transaction_date=date(2026, 12, 8),
            description="Swiggy lunch",
            amount="2200.00",
            transaction_type="expense",
            category="Food and Dining",
            confidence=0.95,
            categorization_source="merchant_rule",
        ),
        Transaction(
            owner_id=user_id,
            transaction_date=date(2026, 12, 14),
            description="Uber airport ride",
            amount="850.00",
            transaction_type="expense",
            category="Transportation",
            confidence=0.95,
            categorization_source="merchant_rule",
        ),
    ]
    db.add_all(rows)
    db.commit()


def test_inr_formatting():
    assert format_inr(123456.78) == "₹1,23,456.78"
    assert format_inr(850) == "₹850.00"
    assert format_inr(-5000) == "-₹5,000.00"


def test_intent_category_and_date_extraction():
    ref = date(2026, 12, 23)
    assert extract_category("how much did i spend on food") == "Food and Dining"
    assert extract_category("show my transportation expenses") == "Transportation"

    this_month = extract_period("this month", ref)
    assert this_month.start_date == date(2026, 12, 1)
    assert this_month.end_date == date(2026, 12, 31)

    last_month = extract_period("last month", ref)
    assert last_month.start_date == date(2026, 11, 1)
    assert last_month.end_date == date(2026, 11, 30)

    months = extract_named_months("compare november and december", ref)
    assert len(months) == 2
    assert classify_intent("compare november and december", months, None) == "compare_periods"


def test_assistant_queries_use_real_db_aggregates(db_session: Session):
    user = User(email="chat@example.com", password_hash="hashed")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    _seed_sample_transactions(db_session, user.id)
    ref = date(2026, 12, 23)

    # 1. Total spent this month
    q1 = answer_financial_question("How much did I spend this month?", user.id, db_session, reference_date=ref)
    assert q1.intent == "total_expenses"
    assert q1.data["total_expenses"] == "21050.00"
    assert "₹21,050.00" in q1.answer

    # 2. Food spending
    q2 = answer_financial_question("How much did I spend on food?", user.id, db_session, reference_date=ref)
    assert q2.intent == "category_spending"
    assert q2.data["total"] == "3700.00"

    # 3. Transportation expenses
    q3 = answer_financial_question("Show my transportation expenses.", user.id, db_session, reference_date=ref)
    assert q3.intent == "category_spending"
    assert q3.data["category"] == "Transportation"
    assert q3.data["total"] == "850.00"

    # 4. Top spending category
    q4 = answer_financial_question("Which category has the highest spending?", user.id, db_session, reference_date=ref)
    assert q4.intent == "top_category"
    assert q4.data["top_category"] == "Rent"

    # 5. Highest single expense
    q5 = answer_financial_question("What was my highest expense?", user.id, db_session, reference_date=ref)
    assert q5.intent == "highest_expense"
    assert q5.data["transaction"]["amount"] == "18000.00"

    # 6. Income
    q6 = answer_financial_question("How much income did I receive?", user.id, db_session, reference_date=ref)
    assert q6.intent == "total_income"
    assert q6.data["total_income"] == "145000.00"

    # 7. Compare November and December
    q7 = answer_financial_question("Compare November and December.", user.id, db_session, reference_date=ref)
    assert q7.intent == "compare_periods"
    assert q7.data["period_1"]["expenses"] == "19500.00"
    assert q7.data["period_2"]["expenses"] == "21050.00"
    assert q7.data["expense_difference"] == "1550.00"

    # 8. Monthly breakdown
    q8 = answer_financial_question("Show my monthly expenses.", user.id, db_session, reference_date=ref)
    assert q8.intent == "monthly_breakdown"
    assert len(q8.data["months"]) == 2

    # 9. Savings disclaimer
    q9 = answer_financial_question("How much did I save?", user.id, db_session, reference_date=ref)
    assert q9.intent == "net_savings"
    assert q9.data["net_cash_flow"] == "104450.00"
    assert q9.disclaimer is not None

    # 10. Where am I spending most
    q10 = answer_financial_question("Where am I spending most of my money?", user.id, db_session, reference_date=ref)
    assert q10.intent == "top_category"
    assert q10.data["top_category"] == "Rent"

    # Unknown query returns helpful guidance without inventing numbers
    unknown = answer_financial_question("Tell me a joke about bananas", user.id, db_session, reference_date=ref)
    assert unknown.understood is False
    assert unknown.intent == "unknown"
    assert "₹" not in unknown.answer


def test_assistant_api_endpoint_user_scoped(
    client: TestClient,
    auth_headers: dict[str, str],
    second_auth_headers: dict[str, str],
):
    client.post(
        "/transactions",
        headers=auth_headers,
        json={
            "transaction_date": "2026-12-10",
            "description": "Swiggy order",
            "amount": "900.00",
            "transaction_type": "expense",
        },
    )

    alice_res = client.post(
        "/assistant/query",
        headers=auth_headers,
        json={"question": "How much did I spend on food?"},
    )
    assert alice_res.status_code == 200
    assert alice_res.json()["data"]["total"] == "900.00"

    bob_res = client.post(
        "/assistant/query",
        headers=second_auth_headers,
        json={"question": "How much did I spend on food?"},
    )
    assert bob_res.status_code == 200
    assert bob_res.json()["data"]["total"] == "0.00"
