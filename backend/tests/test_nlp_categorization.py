from __future__ import annotations

from sqlalchemy.orm import Session

from app.services.categorizer import categorize_transaction
from app.services.ml_classifier import ml_classifier
from app.services.text_preprocessing import extract_keywords, preprocess_text


def test_text_preprocessing_normalizes_upi_description():
    assert preprocess_text("UPI-SWIGGY-ORDER-49283") == "swiggy order"
    assert preprocess_text("POS/AMAZON/PAY/REF9832412@okaxis") == "amazon"
    keywords = extract_keywords("UPI-ZOMATO-FOOD-81234 DELIVERY")
    assert "zomato" in keywords
    assert "food" in keywords
    assert "81234" not in keywords


def test_merchant_rule_categorization(db_session: Session):
    cases = [
        ("UPI-SWIGGY-ORDER-49283", "expense", "Food and Dining"),
        ("UPI-ZOMATO-DINNER-11223", "expense", "Food and Dining"),
        ("UBER TRIP AIRPORT 9911", "expense", "Transportation"),
        ("OLA CAB OFFICE COMMUTE", "expense", "Transportation"),
        ("AMAZON ORDER ELECTRONICS", "expense", "Shopping"),
        ("NETFLIX MONTHLY SUB", "expense", "Subscriptions"),
        ("SPOTIFY PREMIUM PLAN", "expense", "Subscriptions"),
        ("APOLLO PHARMACY BILL 321", "expense", "Healthcare"),
        ("ELECTRICITY BOARD BILL", "expense", "Bills and Utilities"),
    ]
    for desc, ttype, expected in cases:
        result = categorize_transaction(desc, transaction_type=ttype, db=db_session)
        assert result.category == expected, f"{desc}: got {result.category}, expected {expected}"
        assert result.source == "merchant_rule"
        assert result.confidence >= 0.9


def test_ml_model_prediction_and_confidence_threshold(db_session: Session):
    assert ml_classifier.is_loaded, "Trained ML model artifact should be loaded."

    # Unseen phrase without explicit brand rule keyword
    pred = ml_classifier.predict("dental clinic teeth cleaning xray", transaction_type="expense")
    assert pred is not None
    assert pred.category == "Healthcare"
    assert 0.0 <= pred.confidence <= 1.0

    # Ambiguous gibberish falls below a strict threshold and gets flagged Needs Review
    uncertain = categorize_transaction(
        "random transfer xqzv pqlm",
        transaction_type="expense",
        db=db_session,
        threshold=0.90,
    )
    assert uncertain.category == "Needs Review"
    assert uncertain.needs_review is True
    assert uncertain.source == "needs_review"


def test_custom_user_rule_overrides_default(client, auth_headers):
    create_rule = client.post(
        "/merchant-rules",
        headers=auth_headers,
        json={"keyword": "blue tokai", "category": "Food and Dining", "transaction_type": "expense"},
    )
    assert create_rule.status_code == 201

    preview = client.post(
        "/categorize/preview",
        headers=auth_headers,
        json={"description": "POS BLUE TOKAI ROASTERS", "transaction_type": "expense"},
    )
    assert preview.status_code == 200
    assert preview.json()["category"] == "Food and Dining"
    assert preview.json()["source"] == "user_rule"
