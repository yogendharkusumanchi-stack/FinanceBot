from __future__ import annotations

from fastapi.testclient import TestClient


def test_health_endpoint(client: TestClient):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "healthy"


def test_register_and_me(client: TestClient):
    resp = client.post(
        "/auth/register",
        json={"email": "newuser@example.com", "password": "Password123!", "full_name": "New User"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert "access_token" in data
    assert data["user"]["email"] == "newuser@example.com"
    assert "password_hash" not in data["user"]

    me_resp = client.get("/auth/me", headers={"Authorization": f"Bearer {data['access_token']}"})
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "newuser@example.com"


def test_duplicate_registration_rejected(client: TestClient):
    payload = {"email": "dup@example.com", "password": "Password123!"}
    assert client.post("/auth/register", json=payload).status_code == 201
    assert client.post("/auth/register", json=payload).status_code == 409


def test_login_success_and_invalid_credentials(client: TestClient):
    client.post("/auth/register", json={"email": "login@example.com", "password": "Password123!"})

    ok = client.post("/auth/login", json={"email": "login@example.com", "password": "Password123!"})
    assert ok.status_code == 200
    assert ok.json()["token_type"] == "bearer"

    wrong_pw = client.post("/auth/login", json={"email": "login@example.com", "password": "WrongPassword"})
    assert wrong_pw.status_code == 401

    wrong_email = client.post("/auth/login", json={"email": "nobody@example.com", "password": "Password123!"})
    assert wrong_email.status_code == 401


def test_protected_endpoint_requires_token(client: TestClient):
    assert client.get("/transactions").status_code == 401
    assert client.get("/summary").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"}).status_code == 401
