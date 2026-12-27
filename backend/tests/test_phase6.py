from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.rate_limit import rate_limiter
from app.core.redis_client import redis_backend_status, reset_redis_cache
from app.services.export_service import sanitize_csv_cell


def test_budget_crud_alerts_and_isolation(
    client: TestClient,
    auth_headers: dict[str, str],
    second_auth_headers: dict[str, str],
):
    rate_limiter.clear()
    # Create Food budget (₹5,000) for Dec 2026
    created = client.post(
        "/budgets",
        headers=auth_headers,
        json={
            "scope": "category",
            "category": "Food and Dining",
            "amount": "5000.00",
            "period_type": "monthly",
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
            "alert_thresholds": [50, 75, 90, 100],
            "description": "Monthly food cap",
        },
    )
    assert created.status_code == 201, created.text
    bid = created.json()["id"]

    # Duplicate active overlapping budget rejected with 409
    dup = client.post(
        "/budgets",
        headers=auth_headers,
        json={
            "scope": "category",
            "category": "Food and Dining",
            "amount": "4000.00",
            "period_type": "monthly",
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
        },
    )
    assert dup.status_code == 409

    # Create overall budget & confirm investments / income are NOT counted as spend
    overall = client.post(
        "/budgets",
        headers=auth_headers,
        json={
            "scope": "overall",
            "amount": "20000.00",
            "period_type": "monthly",
            "start_date": "2026-12-01",
            "end_date": "2026-12-31",
        },
    )
    assert overall.status_code == 201

    client.post(
        "/transactions",
        headers=auth_headers,
        json={
            "transaction_date": "2026-12-02",
            "description": "SALARY CREDIT",
            "amount": "80000.00",
            "transaction_type": "income",
        },
    )
    client.post(
        "/transactions",
        headers=auth_headers,
        json={
            "transaction_date": "2026-12-05",
            "description": "ZERODHA MUTUAL FUND SIP",
            "amount": "15000.00",
            "transaction_type": "expense",
        },
    )
    client.post(
        "/transactions",
        headers=auth_headers,
        json={
            "transaction_date": "2026-12-08",
            "description": "UPI-SWIGGY-ORDER-111",
            "amount": "5200.00",
            "transaction_type": "expense",
        },
    )

    # Check summary: Food = 5200 (104%, exceeded); Overall excludes ₹15,000 investment -> ₹5,200
    b_res = client.get(f"/budgets/{bid}", headers=auth_headers).json()
    assert b_res["spent"] == "5200.00"
    assert b_res["remaining"] == "-200.00"
    assert b_res["status"] == "exceeded"

    ov_sum = client.get("/budgets/summary", headers=auth_headers).json()
    assert ov_sum["total_spent"] == "5200.00"  # Investment excluded!

    # Threshold alerts triggered ONCE each (50, 75, 90, 100, 101=exceeded)
    alerts1 = client.get("/budgets/alerts", headers=auth_headers).json()
    food_alerts = [a for a in alerts1 if a["budget_id"] == bid]
    assert sorted(a["threshold_percent"] for a in food_alerts) == [50, 75, 90, 100, 101]

    # Re-reading budget summary must NOT create duplicate alerts
    client.get("/budgets/summary", headers=auth_headers)
    alerts2 = client.get("/budgets/alerts", headers=auth_headers).json()
    assert len(alerts2) == len(alerts1)

    # Mark alert read
    aid = food_alerts[0]["id"]
    rd = client.patch(f"/budgets/alerts/{aid}/read", headers=auth_headers)
    assert rd.status_code == 200
    assert rd.json()["is_read"] is True

    # Cross-user isolation
    assert client.get(f"/budgets/{bid}", headers=second_auth_headers).status_code == 404
    assert client.patch(f"/budgets/{bid}", headers=second_auth_headers, json={"amount": "100"}).status_code == 404
    assert client.delete(f"/budgets/{bid}", headers=second_auth_headers).status_code == 404

    # Assistant budget query
    aq = client.post(
        "/assistant/query",
        headers=auth_headers,
        json={"question": "Which categories are over budget?"},
    )
    assert aq.status_code == 200
    assert aq.json()["intent"] == "budget_alerts_query"
    assert "Food and Dining" in aq.json()["answer"]

    # Update & delete
    upd = client.patch(f"/budgets/{bid}", headers=auth_headers, json={"amount": "6000.00"})
    assert upd.status_code == 200
    assert upd.json()["amount"] == "6000.00"
    assert client.delete(f"/budgets/{bid}", headers=auth_headers).status_code == 204


def test_recurring_detection_patterns_and_lifecycle(client: TestClient, auth_headers: dict[str, str]):
    rate_limiter.clear()
    today = date.today()

    # Monthly Netflix (3 payments)
    for m_off in (60, 30, 0):
        client.post(
            "/transactions",
            headers=auth_headers,
            json={
                "transaction_date": (today - timedelta(days=m_off)).isoformat(),
                "description": "NETFLIX MONTHLY SUB",
                "merchant": "Netflix",
                "amount": "649.00",
                "transaction_type": "expense",
            },
        )
    # Weekly coffee (3 payments, variable amount)
    for d_off, amt in [(14, "180.00"), (7, "210.00"), (0, "195.00")]:
        client.post(
            "/transactions",
            headers=auth_headers,
            json={
                "transaction_date": (today - timedelta(days=d_off)).isoformat(),
                "description": "STARBUCKS COFFEE",
                "merchant": "Starbucks",
                "amount": amt,
                "transaction_type": "expense",
            },
        )
    # Quarterly insurance (2 payments ~90 days apart)
    for d_off in (90, 0):
        client.post(
            "/transactions",
            headers=auth_headers,
            json={
                "transaction_date": (today - timedelta(days=d_off)).isoformat(),
                "description": "LIC PREMIUM PAYMENT",
                "merchant": "Lic Premium",
                "amount": "5000.00",
                "transaction_type": "expense",
            },
        )
    # Single transaction (MUST NOT be detected)
    client.post(
        "/transactions",
        headers=auth_headers,
        json={
            "transaction_date": today.isoformat(),
            "description": "CROMA LAPTOP",
            "merchant": "Croma",
            "amount": "55000.00",
            "transaction_type": "expense",
        },
    )
    # Wildly varying amounts (false-positive rejection: CV > 0.60)
    for d_off, amt in [(60, "100.00"), (30, "5000.00"), (0, "150.00")]:
        client.post(
            "/transactions",
            headers=auth_headers,
            json={
                "transaction_date": (today - timedelta(days=d_off)).isoformat(),
                "description": "AMAZON RANDOM",
                "merchant": "Amazon",
                "amount": amt,
                "transaction_type": "expense",
            },
        )

    before_txn_count = client.get("/transactions", headers=auth_headers).json()["total"]
    det = client.post("/recurring-expenses/detect", headers=auth_headers)
    assert det.status_code == 200, det.text
    recs = client.get("/recurring-expenses", headers=auth_headers).json()
    by_merchant = {r["merchant"].lower(): r for r in recs}

    assert "netflix" in by_merchant and by_merchant["netflix"]["frequency"] == "monthly"
    assert "starbucks" in by_merchant and by_merchant["starbucks"]["frequency"] == "weekly"
    assert "lic premium" in by_merchant and by_merchant["lic premium"]["frequency"] == "quarterly"
    assert "croma" not in by_merchant
    assert "amazon" not in by_merchant

    # Detection must NOT auto-create financial transactions
    after_txn_count = client.get("/transactions", headers=auth_headers).json()["total"]
    assert after_txn_count == before_txn_count

    # Confirm, pause, resume, delete
    nid = by_merchant["netflix"]["id"]
    c = client.post(f"/recurring-expenses/{nid}/confirm", headers=auth_headers)
    assert c.status_code == 200 and c.json()["status"] == "confirmed"
    p = client.patch(f"/recurring-expenses/{nid}", headers=auth_headers, json={"status": "paused"})
    assert p.status_code == 200 and p.json()["reminder_status"] == "paused"

    # Assistant recurring query
    rq = client.post(
        "/assistant/query",
        headers=auth_headers,
        json={"question": "What are my recurring expenses?"},
    )
    assert rq.status_code == 200
    assert rq.json()["intent"] == "recurring_summary"

    assert client.delete(f"/recurring-expenses/{nid}", headers=auth_headers).status_code == 204


def test_csv_exports_formula_injection_and_isolation(
    client: TestClient,
    auth_headers: dict[str, str],
    second_auth_headers: dict[str, str],
):
    rate_limiter.clear()
    assert sanitize_csv_cell("=CMD|' /C calc'!A0").startswith("'")
    assert sanitize_csv_cell("+1+1").startswith("'")
    assert sanitize_csv_cell("@SUM(A1)").startswith("'")
    assert sanitize_csv_cell("-500").startswith("'")
    assert sanitize_csv_cell("Swiggy") == "Swiggy"

    # Empty export returns valid header-only CSV
    empty = client.get("/exports/transactions", headers=auth_headers)
    assert empty.status_code == 200
    assert "Date,Description,Merchant" in empty.text
    assert empty.headers["x-content-type-options"] == "nosniff"

    # Create transaction with formula-injection payload
    client.post(
        "/transactions",
        headers=auth_headers,
        json={
            "transaction_date": "2026-12-10",
            "description": "=HYPERLINK(\"http://evil\")",
            "merchant": "@BadVendor",
            "amount": "300.00",
            "transaction_type": "expense",
            "category": "Shopping",
        },
    )
    exp = client.get("/exports/transactions?category=Shopping", headers=auth_headers)
    assert exp.status_code == 200
    assert "'=HYPERLINK" in exp.text
    assert "'@BadVendor" in exp.text

    # Cross-user isolation: Bob's export must NOT include Alice's transaction
    bob_exp = client.get("/exports/transactions", headers=second_auth_headers)
    assert bob_exp.status_code == 200
    assert "HYPERLINK" not in bob_exp.text

    # Analytics / budgets / recurring CSV endpoints all succeed
    assert client.get("/exports/analytics?report_type=categories", headers=auth_headers).status_code == 200
    assert client.get("/exports/analytics?report_type=monthly", headers=auth_headers).status_code == 200
    assert client.get("/exports/budgets", headers=auth_headers).status_code == 200
    assert client.get("/exports/recurring-expenses", headers=auth_headers).status_code == 200


def test_rate_limiting_and_redis_fallback(client: TestClient, auth_headers: dict[str, str], monkeypatch):
    # Verify unreachable Redis falls back safely to in-memory
    monkeypatch.setattr(settings, "redis_url", "redis://127.0.0.1:6399/0")
    reset_redis_cache()
    assert "in_memory" in redis_backend_status()
    monkeypatch.setattr(settings, "redis_url", None)
    reset_redis_cache()

    # Enforce tight rate limit on /exports/budgets -> HTTP 429 + Retry-After
    rate_limiter.clear()
    monkeypatch.setattr(settings, "rate_limit_export_per_minute", 2)
    assert client.get("/exports/budgets", headers=auth_headers).status_code == 200
    assert client.get("/exports/budgets", headers=auth_headers).status_code == 200
    blocked = client.get("/exports/budgets", headers=auth_headers)
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers
    rate_limiter.clear()


def test_notifications_mark_all_read_and_auth_required(client: TestClient, auth_headers: dict[str, str]):
    assert client.get("/budgets").status_code == 401
    assert client.get("/recurring-expenses").status_code == 401
    assert client.get("/notifications").status_code == 401
    assert client.get("/exports/transactions").status_code == 401

    res = client.get("/notifications", headers=auth_headers)
    assert res.status_code == 200
    assert res.json()["unread_count"] == 0

    mark_all = client.post("/notifications/read-all", headers=auth_headers)
    assert mark_all.status_code == 200
