from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services.categorizer import categorize_transaction
from app.services.text_preprocessing import analyze_transaction_text


def test_preprocessing_preserves_metadata_and_handles_prefixes():
    upi = analyze_transaction_text("UPI-SWIGGY-ORDER-49283")
    assert upi.payment_rail == "UPI"
    assert "swiggy" in upi.tokens
    assert upi.detected_merchant == "Swiggy"
    assert any("49283" in ref for ref in upi.references)

    pos = analyze_transaction_text("POS AMAZON PAYMENTS")
    assert pos.payment_rail == "POS"
    assert "amazon" in pos.tokens

    netflix = analyze_transaction_text("NETFLIX.COM SUBSCRIPTION")
    assert "netflix" in netflix.tokens
    assert "subscription" in netflix.lemmas

    refund = analyze_transaction_text("UPI-SWIGGY-REFUND-8812")
    assert refund.is_refund_or_reversal is True
    assert refund.payment_rail == "UPI"

    transfer = analyze_transaction_text("NEFT CR RECEIVED FROM RAHUL")
    assert transfer.is_incoming_transfer is True


def test_exact_merchant_and_subcategory(db_session: Session):
    res = categorize_transaction("UPI-SWIGGY-ORDER-49283", transaction_type="expense", db=db_session)
    assert res.category == "Food and Dining"
    assert res.subcategory == "Food Delivery"
    assert res.confidence == 0.95
    assert res.method == "merchant_rule"
    assert res.review_status == "auto_approved"
    assert "swiggy" in res.evidence.lower()

    uber = categorize_transaction("UBER TRIP PAYMENT", transaction_type="expense", db=db_session)
    assert uber.category == "Transportation"
    assert uber.subcategory == "Ride Hailing"

    pos_amazon = categorize_transaction("POS AMAZON PAYMENTS", transaction_type="expense", db=db_session)
    assert pos_amazon.category == "Shopping"
    assert pos_amazon.subcategory == "Online Retail"

    nf = categorize_transaction("NETFLIX.COM SUBSCRIPTION", transaction_type="expense", db=db_session)
    assert nf.category == "Subscriptions"
    assert nf.subcategory == "Streaming"


def test_merchant_aliases_and_token_boundaries(db_session: Session):
    swgy = categorize_transaction("UPI SWGY ORDER 1234", transaction_type="expense", db=db_session)
    assert swgy.category == "Food and Dining"
    assert swgy.method == "merchant_alias"
    assert swgy.detected_merchant == "Swiggy"

    amzn = categorize_transaction("POS AMZN MKP 9981", transaction_type="expense", db=db_session)
    assert amzn.category == "Shopping"
    assert amzn.method == "merchant_alias"
    assert amzn.detected_merchant == "Amazon"

    # False substring matches MUST NOT trigger merchant rules
    cola = categorize_transaction("COLA BEVERAGE KIOSK", transaction_type="expense", db=db_session)
    assert cola.category != "Transportation"  # must NOT match "ola"

    toaster = categorize_transaction("TOASTER APPLIANCE SHOP", transaction_type="expense", db=db_session)
    assert toaster.category != "Transportation"  # must NOT match "auto"


def test_merchant_keyword_combinations_override_bare_merchant(db_session: Session):
    prime = categorize_transaction("AMAZON PRIME RENEWAL", transaction_type="expense", db=db_session)
    assert prime.category == "Subscriptions"
    assert prime.subcategory == "Streaming"
    assert prime.method == "keyword_combination"

    fresh = categorize_transaction("AMAZON FRESH GROCERIES", transaction_type="expense", db=db_session)
    assert fresh.category == "Food and Dining"
    assert fresh.subcategory == "Groceries"

    uber_eats = categorize_transaction("UBER EATS DINNER", transaction_type="expense", db=db_session)
    assert uber_eats.category == "Food and Dining"
    assert uber_eats.subcategory == "Food Delivery"


def test_refunds_reversals_and_incoming_transfers(db_session: Session):
    # Income refund mentioning a merchant must NOT become Shopping
    refund_in = categorize_transaction(
        "REFUND FROM AMAZON ORDER 12345", transaction_type="income", db=db_session
    )
    assert refund_in.category == "Refund / Reversal"
    assert refund_in.subcategory == "Merchant Refund"
    assert refund_in.is_refund is True
    assert refund_in.method == "refund_reversal_pattern"

    # Reversal recorded as expense should flag Needs Review (direction mismatch)
    refund_exp = categorize_transaction(
        "IMPS REVERSAL FAILED TXN 9912", transaction_type="expense", db=db_session
    )
    assert refund_exp.category == "Needs Review"
    assert refund_exp.subcategory == "Direction Mismatch"
    assert refund_exp.needs_review is True

    # Incoming personal transfer flagged for review
    incoming = categorize_transaction(
        "NEFT CR RECEIVED FROM RAHUL", transaction_type="income", db=db_session
    )
    assert incoming.is_transfer is True
    assert incoming.needs_review is True
    assert incoming.subcategory == "Incoming Transfer"


def test_financial_category_and_conflicting_keywords(db_session: Session):
    sip = categorize_transaction("ZERODHA MUTUAL FUND SIP", transaction_type="expense", db=db_session)
    assert sip.category == "Financial"
    assert sip.subcategory == "Investments"

    emi = categorize_transaction("MONTHLY LOAN EMI DEBIT", transaction_type="expense", db=db_session)
    assert emi.category == "Financial"
    assert emi.subcategory == "Loan & EMI"

    # Equal-weight conflicting keywords from two categories -> Needs Review (do not guess!)
    conflict = categorize_transaction("CAFE PETROL", transaction_type="expense", db=db_session)
    assert conflict.category == "Needs Review"
    assert conflict.subcategory == "Conflicting Signals"
    assert conflict.needs_review is True


def test_unknown_description_does_not_get_random_category(db_session: Session):
    unknown = categorize_transaction("12345", transaction_type="expense", db=db_session)
    assert unknown.category == "Needs Review"
    assert unknown.needs_review is True
    assert unknown.review_status == "needs_review"


def test_phase4_api_endpoints_and_ownership(
    client: TestClient,
    auth_headers: dict[str, str],
    second_auth_headers: dict[str, str],
):
    # Enriched GET /categories preserves legacy fields
    cats = client.get("/categories")
    assert cats.status_code == 200
    body = cats.json()
    assert "Financial" in body["expense_categories"]
    assert "Refund / Reversal" in body["income_categories"]
    assert len(body["category_details"]) >= 16

    # Raw POST /transactions/categorize preview
    prev = client.post(
        "/transactions/categorize",
        headers=auth_headers,
        json={"description": "UPI-SWIGGY-ORDER-49283", "transaction_type": "expense"},
    )
    assert prev.status_code == 200
    p = prev.json()
    assert p["category"] == "Food and Dining"
    assert p["subcategory"] == "Food Delivery"
    assert p["method"] == "merchant_rule"
    assert p["payment_rail"] == "UPI"
    assert p["saved"] is False

    # Create one auto-categorized + one uncategorized transaction
    t1 = client.post(
        "/transactions",
        headers=auth_headers,
        json={
            "transaction_date": "2026-12-20",
            "description": "UPI-SWIGGY-ORDER-49283",
            "amount": "320.00",
            "transaction_type": "expense",
        },
    ).json()
    t2 = client.post(
        "/transactions",
        headers=auth_headers,
        json={
            "transaction_date": "2026-12-21",
            "description": "CAFE PETROL",
            "amount": "500.00",
            "transaction_type": "expense",
        },
    ).json()
    assert t2["category"] == "Needs Review"

    # GET /transactions/uncategorized returns only t2 for Alice, 0 for Bob
    unc_alice = client.get("/transactions/uncategorized", headers=auth_headers)
    assert unc_alice.status_code == 200
    assert unc_alice.json()["total"] == 1
    assert unc_alice.json()["items"][0]["id"] == t2["id"]

    unc_bob = client.get("/transactions/uncategorized", headers=second_auth_headers)
    assert unc_bob.json()["total"] == 0

    # Cross-user access blocked on categorize & override
    assert (
        client.post(
            "/transactions/categorize",
            headers=second_auth_headers,
            json={"transaction_id": t1["id"], "save": True},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/transactions/{t2['id']}/category",
            headers=second_auth_headers,
            json={"category": "Food and Dining"},
        ).status_code
        == 404
    )

    # Manual category override + custom rule creation
    override = client.patch(
        f"/transactions/{t2['id']}/category",
        headers=auth_headers,
        json={
            "category": "Transportation",
            "subcategory": "Fuel",
            "create_rule": True,
            "rule_keyword": "cafe petrol",
        },
    )
    assert override.status_code == 200
    ov = override.json()
    assert ov["category"] == "Transportation"
    assert ov["subcategory"] == "Fuel"
    assert ov["is_corrected"] is True
    assert ov["review_status"] == "manually_corrected"

    # Bulk categorize must SKIP manually corrected t2 unless force_override=True
    bulk = client.post(
        "/transactions/bulk-categorize",
        headers=auth_headers,
        json={"only_uncategorized": False, "force_override": False},
    )
    assert bulk.status_code == 200
    b = bulk.json()
    assert b["processed_count"] == 2
    assert b["updated_count"] == 1
    assert b["skipped_corrected_count"] == 1

    # Verify t2 kept its manual correction
    t2_after = client.get(f"/transactions/{t2['id']}", headers=auth_headers).json()
    assert t2_after["category"] == "Transportation"
    assert t2_after["is_corrected"] is True
