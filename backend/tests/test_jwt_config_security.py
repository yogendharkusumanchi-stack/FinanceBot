from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.config import DEV_DEFAULT_JWT_SECRET, Settings, settings
from app.core.security import create_access_token, decode_access_token


def _clear_jwt_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)


def test_production_accepts_strong_random_secrets(monkeypatch: pytest.MonkeyPatch):
    _clear_jwt_env(monkeypatch)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    prod_db_url = "postgresql+psycopg://db.internal:5432/financebot"
    prod_cors = "https://app.example.com"
    url_safe_secret = secrets.token_urlsafe(48)
    cfg = Settings(
        _env_file=None,
        environment="production",
        jwt_secret_key=url_safe_secret,
        database_url=prod_db_url,
        cors_origins=prod_cors,
    )
    cfg.validate_production_secrets()
    assert url_safe_secret not in repr(cfg)

    hex_secret = secrets.token_hex(24)  # 48 chars
    cfg_hex = Settings(
        _env_file=None,
        environment="production",
        jwt_secret_key=hex_secret,
        database_url=prod_db_url,
        cors_origins=prod_cors,
    )
    cfg_hex.validate_production_secrets()
    assert hex_secret not in repr(cfg_hex)


def test_production_rejects_missing_or_empty_secret(monkeypatch: pytest.MonkeyPatch):
    _clear_jwt_env(monkeypatch)

    with pytest.raises(RuntimeError) as missing_exc:
        Settings(_env_file=None, environment="production")
    assert DEV_DEFAULT_JWT_SECRET not in str(missing_exc.value)

    for blank in ("", "   ", "\t\n"):
        with pytest.raises(RuntimeError) as empty_exc:
            Settings(_env_file=None, environment="production", jwt_secret_key=blank)
        assert "JWT_SECRET_KEY" in str(empty_exc.value)


@pytest.mark.parametrize(
    "placeholder",
    [
        DEV_DEFAULT_JWT_SECRET,
        "replace-with-a-strong-secret-at-least-32-characters-long",
        "replace-with-a-generated-secret-at-least-48-characters-long",
        "changeme-" + "x" * 45,
        "your-secret-value-for-financebot-production-environment",
        "example-secret-key-for-testing-only-do-not-use-in-prod",
        "placeholder-" + secrets.token_urlsafe(36),
    ],
)
def test_production_rejects_placeholders_without_leaking_value(
    monkeypatch: pytest.MonkeyPatch,
    placeholder: str,
):
    _clear_jwt_env(monkeypatch)
    with pytest.raises(RuntimeError) as exc:
        Settings(_env_file=None, environment="production", jwt_secret_key=placeholder)
    assert placeholder not in str(exc.value)


@pytest.mark.parametrize(
    "weak_secret",
    [
        "a" * 47,  # too short (even with high uniqueness below)
        secrets.token_urlsafe(24),  # 32 chars (< 48)
        "a" * 64,  # single repeated character
        "Ab1!" * 16,  # 64 chars, only 4 unique chars
        "AbCdEfGh12345678" * 3,  # 48 chars, 16 unique, periodic repeat
        "abcdefghijklmnopqrstuvwxyz0123456789abcdefghijkl",  # predictable run
        "K9!x" + " " * 60,  # padded short secret
    ],
)
def test_production_rejects_weak_or_short_secrets_without_leaking_value(
    monkeypatch: pytest.MonkeyPatch,
    weak_secret: str,
):
    _clear_jwt_env(monkeypatch)
    with pytest.raises(RuntimeError) as exc:
        Settings(_env_file=None, environment="production", jwt_secret_key=weak_secret)
    assert weak_secret not in str(exc.value)


def test_production_environment_normalization_and_runtime_check(monkeypatch: pytest.MonkeyPatch):
    _clear_jwt_env(monkeypatch)
    weak = "short-weak-value"
    with pytest.raises(RuntimeError) as exc:
        Settings(_env_file=None, environment="  Production  ", jwt_secret_key=weak)
    assert weak not in str(exc.value)

    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "jwt_secret_key", weak)
    with pytest.raises(RuntimeError) as rt_exc:
        settings.validate_production_secrets()
    assert weak not in str(rt_exc.value)


def test_development_configuration_still_works(monkeypatch: pytest.MonkeyPatch):
    _clear_jwt_env(monkeypatch)
    dev_cfg = Settings(_env_file=None, environment="development")
    dev_cfg.validate_production_secrets()
    assert DEV_DEFAULT_JWT_SECRET not in repr(dev_cfg)

    strong = secrets.token_urlsafe(48)
    dev_custom = Settings(_env_file=None, environment="development", jwt_secret_key=strong)
    dev_custom.validate_production_secrets()
    assert strong not in repr(dev_custom)


def test_jwt_sign_verify_and_reject_invalid_or_wrong_secret(client: TestClient):
    token, expires_in = create_access_token(user_id=42, email="jwtcheck@example.com")
    assert expires_in > 0
    payload = decode_access_token(token)
    assert payload["sub"] == "42"
    assert payload["email"] == "jwtcheck@example.com"

    # Token signed with a different secret must be rejected
    wrong_secret = secrets.token_urlsafe(48)
    forged = jwt.encode(
        {
            "sub": "42",
            "email": "jwtcheck@example.com",
            "iat": int(datetime.now(timezone.utc).timestamp()),
            "exp": int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp()),
        },
        wrong_secret,
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(HTTPException) as forged_exc:
        decode_access_token(forged)
    assert forged_exc.value.status_code == 401
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401

    # Expired token must be rejected
    expired = jwt.encode(
        {
            "sub": "42",
            "email": "jwtcheck@example.com",
            "iat": int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()),
            "exp": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp()),
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(HTTPException) as exp_exc:
        decode_access_token(expired)
    assert exp_exc.value.status_code == 401
