from __future__ import annotations

from fastapi.testclient import TestClient


def test_transaction_crud_and_summary(client: TestClient, auth_headers: dict[str, str]):
    # Create income
    inc = client.post(
        "/transactions",
        headers=auth_headers,
        json={
            "transaction_date": "2026-12-01",
            "description": "SALARY CREDIT FROM EMPLOYER",
            "amount": "80000.00",
            "transaction_type": "income",
        },
    )
    assert inc.status_code == 201
    assert inc.json()["category"] == "Salary"

    # Create expense (auto-categorized via merchant rule)
    exp = client.post(
        "/transactions",
        headers=auth_headers,
        json={
            "transaction_date": "2026-12-05",
            "description": "UPI-SWIGGY-ORDER-49283",
            "amount": "650.50",
            "transaction_type": "expense",
        },
    )
    assert exp.status_code == 201
    txn_id = exp.json()["id"]
    assert exp.json()["category"] == "Food and Dining"
    assert exp.json()["amount"] == "650.50"

    # Retrieve single
    get_one = client.get(f"/transactions/{txn_id}", headers=auth_headers)
    assert get_one.status_code == 200
    assert get_one.json()["description"] == "UPI-SWIGGY-ORDER-49283"

    # List & filter
    lst = client.get("/transactions?transaction_type=expense&search=swiggy", headers=auth_headers)
    assert lst.status_code == 200
    assert lst.json()["total"] == 1

    # Update category -> records correction and feedback
    upd = client.patch(
        f"/transactions/{txn_id}",
        headers=auth_headers,
        json={"category": "Entertainment", "amount": "700.00"},
    )
    assert upd.status_code == 200
    assert upd.json()["category"] == "Entertainment"
    assert upd.json()["is_corrected"] is True
    assert upd.json()["amount"] == "700.00"

    # Summary matches database exactly
    summary = client.get("/summary", headers=auth_headers)
    assert summary.status_code == 200
    body = summary.json()
    assert body["total_income"] == "80000.00"
    assert body["total_expenses"] == "700.00"
    assert body["net_cash_flow"] == "79300.00"

    # Model status shows saved feedback entry
    status_res = client.get("/model/status", headers=auth_headers)
    assert status_res.status_code == 200
    assert status_res.json()["total_feedback_entries"] == 1

    # Delete
    deleted = client.delete(f"/transactions/{txn_id}", headers=auth_headers)
    assert deleted.status_code == 204
    assert client.get(f"/transactions/{txn_id}", headers=auth_headers).status_code == 404


def test_user_data_isolation(
    client: TestClient,
    auth_headers: dict[str, str],
    second_auth_headers: dict[str, str],
):
    created = client.post(
        "/transactions",
        headers=auth_headers,
        json={
            "transaction_date": "2026-12-10",
            "description": "PRIVATE EXPENSE",
            "amount": "5000.00",
            "transaction_type": "expense",
            "category": "Shopping",
        },
    )
    assert created.status_code == 201
    txn_id = created.json()["id"]

    # Bob cannot read, update, or delete Alice's transaction
    assert client.get(f"/transactions/{txn_id}", headers=second_auth_headers).status_code == 404
    assert (
        client.patch(
            f"/transactions/{txn_id}",
            headers=second_auth_headers,
            json={"amount": "1.00"},
        ).status_code
        == 404
    )
    assert client.delete(f"/transactions/{txn_id}", headers=second_auth_headers).status_code == 404

    bob_list = client.get("/transactions", headers=second_auth_headers)
    assert bob_list.status_code == 200
    assert bob_list.json()["total"] == 0

    bob_summary = client.get("/summary", headers=second_auth_headers)
    assert bob_summary.json()["total_expenses"] == "0.00"
