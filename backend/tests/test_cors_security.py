from __future__ import annotations

import secrets

import pytest
from fastapi.testclient import TestClient

from app.core.config import DEFAULT_DEV_CORS_ORIGINS, Settings, settings


def _clear_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)


def _prod_base() -> dict[str, str]:
    return {
        "environment": "production",
        "jwt_secret_key": secrets.token_urlsafe(48),
        "database_url": "postgresql+psycopg://db.internal:5432/financebot",
    }


def test_development_localhost_and_multiple_origins(monkeypatch: pytest.MonkeyPatch):
    _clear_env(monkeypatch)
    default_cfg = Settings(_env_file=None, environment="development")
    assert default_cfg.cors_origins == DEFAULT_DEV_CORS_ORIGINS
    assert "http://localhost:5173" in default_cfg.cors_origin_list
    assert "http://127.0.0.1:5173" in default_cfg.cors_origin_list

    multi_cfg = Settings(
        _env_file=None,
        environment="development",
        cors_origins="http://localhost:5173/, http://127.0.0.1:4173, https://staging.example.com",
    )
    assert multi_cfg.cors_origin_list == [
        "http://localhost:5173",
        "http://127.0.0.1:4173",
        "https://staging.example.com",
    ]


def test_production_rejects_missing_or_empty_cors_origins(monkeypatch: pytest.MonkeyPatch):
    _clear_env(monkeypatch)
    base = _prod_base()

    with pytest.raises(RuntimeError, match="CORS_ORIGINS"):
        Settings(_env_file=None, **base)

    for blank in ("", "   ", " , , "):
        with pytest.raises(RuntimeError, match="CORS_ORIGINS"):
            Settings(_env_file=None, **base, cors_origins=blank)


@pytest.mark.parametrize(
    "bad_origin",
    [
        "*",
        "https://*.vercel.app",
        "null",
        "http://app.example.com",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "https://app.example.com/dashboard",
        "https://app.example.com?ref=1",
        "https://app.example.com#section",
        "https://user:pass@app.example.com",
        "ftp://app.example.com",
        "app.example.com",
        "https://app.example.com:notaport",
    ],
)
def test_production_rejects_wildcard_http_localhost_and_malformed_origins(
    monkeypatch: pytest.MonkeyPatch,
    bad_origin: str,
):
    _clear_env(monkeypatch)
    with pytest.raises(RuntimeError):
        Settings(_env_file=None, **_prod_base(), cors_origins=bad_origin)


def test_development_rejects_wildcard_and_malformed_origins(monkeypatch: pytest.MonkeyPatch):
    _clear_env(monkeypatch)
    for bad in ("*", "https://*.example.com", "null", "not-a-url", "http://localhost:5173/api"):
        with pytest.raises(RuntimeError):
            Settings(_env_file=None, environment="development", cors_origins=bad)


def test_production_accepts_valid_explicit_https_origins(monkeypatch: pytest.MonkeyPatch):
    _clear_env(monkeypatch)
    cfg = Settings(
        _env_file=None,
        **_prod_base(),
        cors_origins="https://LedgerLens.Example.com/, https://preview.example.com:8443",
    )
    assert cfg.cors_origin_list == [
        "https://ledgerlens.example.com",
        "https://preview.example.com:8443",
    ]


def test_options_preflight_allows_configured_origin_and_blocks_arbitrary_origin(client: TestClient):
    allowed_origin = settings.cors_origin_list[0]
    ok_resp = client.options(
        "/auth/login",
        headers={
            "Origin": allowed_origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type, Authorization",
        },
    )
    assert ok_resp.status_code == 200
    assert ok_resp.headers.get("access-control-allow-origin") == allowed_origin
    assert ok_resp.headers.get("access-control-allow-credentials") == "true"

    evil_origin = "https://untrusted.example.invalid"
    blocked_resp = client.options(
        "/auth/login",
        headers={
            "Origin": evil_origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )
    assert blocked_resp.headers.get("access-control-allow-origin") is None
    assert blocked_resp.headers.get("access-control-allow-origin") != "*"
    assert blocked_resp.headers.get("access-control-allow-origin") != evil_origin

    # Simple GET from untrusted origin must also NOT reflect the origin header
    get_resp = client.get("/health", headers={"Origin": evil_origin})
    assert get_resp.status_code == 200
    assert get_resp.headers.get("access-control-allow-origin") is None
