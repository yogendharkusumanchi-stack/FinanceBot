from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.transaction import Transaction
from app.models.user import User
from app.services.assistant.date_parser import extract_comparison_periods, extract_period
from app.services.assistant.query_preprocessor import preprocess_query
from app.services.assistant_service import answer_financial_question, clear_assistant_context


def _seed_rich_data(db: Session, user_id: int) -> None:
    txns = [
        # November 2026
        Transaction(
            owner_id=user_id,
            transaction_date=date(2026, 11, 1),
            description="November Salary",
            merchant="Employer",
            amount="80000.00",
            transaction_type="income",
            category="Salary",
            subcategory="Monthly Salary",
            confidence=1.0,
            categorization_source="manual",
        ),
        Transaction(
            owner_id=user_id,
            transaction_date=date(2026, 11, 10),
            description="Swiggy Dinner",
            merchant="Swiggy",
            amount="1200.00",
            transaction_type="expense",
            category="Food and Dining",
            subcategory="Food Delivery",
            confidence=0.95,
            categorization_source="merchant_rule",
        ),
        Transaction(
            owner_id=user_id,
            transaction_date=date(2026, 11, 18),
            description="Blinkit Groceries",
            merchant="Blinkit",
            amount="2800.00",
            transaction_type="expense",
            category="Food and Dining",
            subcategory="Groceries",
            confidence=0.95,
            categorization_source="merchant_rule",
        ),
        # December 2026
        Transaction(
            owner_id=user_id,
            transaction_date=date(2026, 12, 1),
            description="December Salary",
            merchant="Employer",
            amount="85000.00",
            transaction_type="income",
            category="Salary",
            subcategory="Monthly Salary",
            confidence=1.0,
            categorization_source="manual",
        ),
        Transaction(
            owner_id=user_id,
            transaction_date=date(2026, 12, 5),
            description="House Rent",
            merchant="Landlord",
            amount="20000.00",
            transaction_type="expense",
            category="Rent",
            subcategory="House Rent",
            confidence=0.95,
            categorization_source="merchant_rule",
        ),
        Transaction(
            owner_id=user_id,
            transaction_date=date(2026, 12, 10),
            description="Zerodha Mutual Fund SIP",
            merchant="Zerodha",
            amount="10000.00",
            transaction_type="expense",
            category="Financial",
            subcategory="Investments",
            confidence=0.95,
            categorization_source="merchant_rule",
        ),
        Transaction(
            owner_id=user_id,
            transaction_date=date(2026, 12, 22),
            description="Swiggy Lunch",
            merchant="Swiggy",
            amount="600.00",
            transaction_type="expense",
            category="Food and Dining",
            subcategory="Food Delivery",
            confidence=0.95,
            categorization_source="merchant_rule",
        ),
        Transaction(
            owner_id=user_id,
            transaction_date=date(2026, 12, 24),
            description="Blinkit Groceries",
            merchant="Blinkit",
            amount="1500.00",
            transaction_type="expense",
            category="Food and Dining",
            subcategory="Groceries",
            confidence=0.95,
            categorization_source="merchant_rule",
        ),
        Transaction(
            owner_id=user_id,
            transaction_date=date(2026, 12, 25),
            description="Netflix Subscription",
            merchant="Netflix",
            amount="649.00",
            transaction_type="expense",
            category="Subscriptions",
            subcategory="Streaming",
            confidence=0.95,
            categorization_source="merchant_rule",
        ),
        Transaction(
            owner_id=user_id,
            transaction_date=date(2026, 12, 26),
            description="Amazon Refund Order 998",
            merchant="Amazon",
            amount="1000.00",
            transaction_type="income",
            category="Refund / Reversal",
            subcategory="Merchant Refund",
            confidence=0.92,
            categorization_source="refund_reversal_pattern",
        ),
    ]
    db.add_all(txns)
    db.commit()


def test_phase5_date_parser_ranges():
    ref = date(2026, 12, 27)
    last7 = extract_period(preprocess_query("Show expenses for the last seven days").normalized, ref)
    assert last7.start_date == date(2026, 12, 21)
    assert last7.end_date == date(2026, 12, 27)

    last30 = extract_period(preprocess_query("last 30 days").normalized, ref)
    assert last30.start_date == date(2026, 11, 28)
    assert last30.end_date == date(2026, 12, 27)

    explicit = extract_period(preprocess_query("from 2026-12-01 to 2026-12-15").normalized, ref)
    assert explicit.start_date == date(2026, 12, 1)
    assert explicit.end_date == date(2026, 12, 15)

    this_week = extract_period(preprocess_query("this week").normalized, ref)
    assert this_week.start_date == date(2026, 12, 21)
    assert this_week.end_date == date(2026, 12, 27)

    cmp_pair = extract_comparison_periods(preprocess_query("Compare this month with last month").normalized, ref)
    assert cmp_pair is not None
    assert cmp_pair[0].start_date == date(2026, 12, 1)
    assert cmp_pair[1].start_date == date(2026, 11, 1)


def test_phase5_paraphrases_subcategory_merchant_and_refunds(db_session: Session):
    user = User(email="p5@example.com", password_hash="hashed")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    _seed_rich_data(db_session, user.id)
    ref = date(2026, 12, 27)

    # Paraphrases map to the exact same food total (1200 + 2800 + 600 + 1500 = 6100)
    for q in [
        "What did I spend on food?",
        "How much money went towards food?",
        "Show my food expenses.",
        "Tell me my food spending.",
    ]:
        res = answer_financial_question(q, user.id, db_session, reference_date=ref)
        assert res.intent == "category_spending", q
        assert res.data["total"] == "6100.00", f"{q}: got {res.data}"

    # Subcategory query: groceries (2800 + 1500 = 4300)
    groc = answer_financial_question("How much did I spend on groceries?", user.id, db_session, reference_date=ref)
    assert groc.intent == "subcategory_spending"
    assert groc.data["total"] == "4300.00"

    # Subcategory query: investments (10000)
    inv = answer_financial_question("How much did I spend on investments?", user.id, db_session, reference_date=ref)
    assert inv.intent == "subcategory_spending"
    assert inv.data["total"] == "10000.00"

    # Merchant query: Swiggy (1200 + 600 = 1800)
    swgy = answer_financial_question("How much did I spend on Swiggy?", user.id, db_session, reference_date=ref)
    assert swgy.intent == "merchant_spending"
    assert swgy.data["total"] == "1800.00"

    # Top merchant
    top_m = answer_financial_question("Which merchant received the most money?", user.id, db_session, reference_date=ref)
    assert top_m.intent == "top_merchants"
    assert top_m.data["merchants"][0]["merchant"] == "Landlord"

    # Top 5 spending categories
    top_c = answer_financial_question("What are my top five spending categories?", user.id, db_session, reference_date=ref)
    assert top_c.intent == "top_categories"
    assert len(top_c.data["categories"]) == 4  # 4 distinct expense categories in fixture

    # Lowest expense (600 Swiggy)
    low = answer_financial_question("What was my lowest expense?", user.id, db_session, reference_date=ref)
    assert low.intent == "lowest_expense"
    assert low.data["transaction"]["amount"] == "600.00"

    # Average monthly spending: Nov 4000, Dec 32749 -> avg 18374.50
    avg = answer_financial_question("What is my average monthly spending?", user.id, db_session, reference_date=ref)
    assert avg.intent == "average_spending"
    assert avg.data["average_monthly_spending"] == "18374.50"

    # Refunds separated cleanly
    rfd = answer_financial_question("How much did I receive through refunds?", user.id, db_session, reference_date=ref)
    assert rfd.intent == "refund_summary"
    assert rfd.data["refund_total"] == "1000.00"

    # Rolling 7 days (Dec 21..Dec 27): Swiggy 600 + Blinkit 1500 + Netflix 649 = 2749
    w7 = answer_financial_question("Show my expenses for the last seven days.", user.id, db_session, reference_date=ref)
    assert w7.intent == "transaction_history"
    assert w7.data["total"] == "2749.00"
    assert w7.data["transaction_count"] == 3


def test_phase5_followup_context_and_isolation(db_session: Session):
    alice = User(email="alice_p5@example.com", password_hash="hashed")
    bob = User(email="bob_p5@example.com", password_hash="hashed")
    db_session.add_all([alice, bob])
    db_session.commit()
    db_session.refresh(alice)
    db_session.refresh(bob)
    _seed_rich_data(db_session, alice.id)
    ref = date(2026, 12, 27)
    sid = "conv_1"

    # Clear any leftover state
    clear_assistant_context(alice.id)
    clear_assistant_context(bob.id)

    # Ambiguous follow-up without prior context asks for clarification
    ambig = answer_financial_question("What about last month?", alice.id, db_session, reference_date=ref, session_id=sid)
    assert ambig.needs_clarification is True

    # Turn 1: total this month (Dec 2026 = 32749)
    t1 = answer_financial_question("How much did I spend this month?", alice.id, db_session, reference_date=ref, session_id=sid)
    assert t1.data["total_expenses"] == "32749.00"

    # Turn 2: follow-up inherits "this month" (Dec food = 600 + 1500 = 2100)
    t2 = answer_financial_question("How much on food?", alice.id, db_session, reference_date=ref, session_id=sid)
    assert t2.follow_up_used is True
    assert t2.data["total"] == "2100.00"

    # Turn 3: follow-up inherits category "Food and Dining" for "last month" (Nov food = 1200 + 2800 = 4000)
    t3 = answer_financial_question("What about last month?", alice.id, db_session, reference_date=ref, session_id=sid)
    assert t3.follow_up_used is True
    assert t3.data["category"] == "Food and Dining"
    assert t3.data["total"] == "4000.00"

    # Bob sharing the same session_id string gets NO context from Alice!
    bob_follow = answer_financial_question("What about last month?", bob.id, db_session, reference_date=ref, session_id=sid)
    assert bob_follow.needs_clarification is True


def test_phase5_analytics_endpoints_and_empty_safety(
    client: TestClient,
    auth_headers: dict[str, str],
):
    # Empty user safety (no division by zero, clean zeros)
    empty_sum = client.get("/analytics/summary", headers=auth_headers)
    assert empty_sum.status_code == 200
    assert empty_sum.json()["total_expenses"] == "0.00"
    assert empty_sum.json()["average_monthly_spending"] == "0.00"

    # Invalid date range rejected
    bad_range = client.get(
        "/analytics/summary?start_date=2026-12-31&end_date=2026-12-01",
        headers=auth_headers,
    )
    assert bad_range.status_code == 400

    # Add transactions and hit all new analytics routes
    client.post(
        "/transactions",
        headers=auth_headers,
        json={
            "transaction_date": "2026-12-10",
            "description": "UPI-SWIGGY-ORDER-49283",
            "amount": "450.00",
            "transaction_type": "expense",
        },
    )
    client.post(
        "/transactions",
        headers=auth_headers,
        json={
            "transaction_date": "2026-12-15",
            "description": "REFUND FROM AMAZON ORDER 101",
            "amount": "200.00",
            "transaction_type": "income",
        },
    )

    s = client.get("/analytics/summary", headers=auth_headers).json()
    assert s["total_expenses"] == "450.00"
    assert s["refund_total"] == "200.00"
    assert s["net_spending_after_refunds"] == "250.00"

    sub = client.get("/analytics/subcategories", headers=auth_headers).json()
    assert sub["subcategories"][0]["subcategory"] == "Food Delivery"

    mer = client.get("/analytics/merchants?limit=5", headers=auth_headers).json()
    assert mer["merchants"][0]["merchant"] == "Swiggy"

    tr_d = client.get("/analytics/trends?granularity=daily", headers=auth_headers).json()
    assert tr_d["granularity"] == "daily"
    assert len(tr_d["points"]) == 2

    cmp_res = client.get("/analytics/comparison", headers=auth_headers)
    assert cmp_res.status_code == 200
    assert cmp_res.json()["expense_percent_change"] is None  # zero division handled safely

    # Context clear endpoint
    clr = client.post("/assistant/context/clear", headers=auth_headers, json={"session_id": "abc"})
    assert clr.status_code == 200
