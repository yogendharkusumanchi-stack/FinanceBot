from __future__ import annotations

from fastapi.testclient import TestClient


def test_csv_import_and_duplicate_prevention(client: TestClient, auth_headers: dict[str, str]):
    csv_content = (
        "date,description,amount,type,merchant\n"
        "2026-12-01,SALARY CREDIT FROM EMPLOYER,90000,income,Employer\n"
        "2026-12-02,UPI-SWIGGY-ORDER-49283,450,expense,Swiggy\n"
        "2026-12-03,UPI-UBER-TRIP-78219,280,expense,Uber\n"
    ).encode("utf-8")

    first = client.post(
        "/transactions/import",
        headers=auth_headers,
        files={"file": ("december.csv", csv_content, "text/csv")},
    )
    assert first.status_code == 200, first.text
    summary1 = first.json()
    assert summary1["imported_count"] == 3
    assert summary1["duplicate_count"] == 0
    assert summary1["failed_count"] == 0

    # Re-uploading same CSV skips all rows as duplicates
    second = client.post(
        "/transactions/import",
        headers=auth_headers,
        files={"file": ("december.csv", csv_content, "text/csv")},
    )
    assert second.status_code == 200
    summary2 = second.json()
    assert summary2["imported_count"] == 0
    assert summary2["duplicate_count"] == 3


def test_csv_import_invalid_dates_and_amounts(client: TestClient, auth_headers: dict[str, str]):
    csv_content = (
        "txn_date,narration,debit,credit\n"
        "not-a-date,BAD DATE ROW,500,\n"
        "2026-12-04,BAD AMOUNT ROW,abc,\n"
        "2026-12-05,ZERO AMOUNT ROW,0,\n"
        "2026-12-06,NETFLIX MONTHLY STREAMING PLAN,649,\n"
        "2026-12-07,FREELANCE WEB DESIGN PAYMENT,,15000\n"
    ).encode("utf-8")

    res = client.post(
        "/transactions/import",
        headers=auth_headers,
        files={"file": ("statement.csv", csv_content, "text/csv")},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total_rows"] == 5
    assert body["imported_count"] == 2
    assert body["failed_count"] == 3
    assert len(body["errors"]) == 3


def test_csv_import_rejects_non_csv_file(client: TestClient, auth_headers: dict[str, str]):
    res = client.post(
        "/transactions/import",
        headers=auth_headers,
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert res.status_code == 400
