from __future__ import annotations

import secrets
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core.config import (
    BACKEND_DIR,
    DEFAULT_DB_PATH,
    DEFAULT_DB_URL,
    PROJECT_ROOT,
    Settings,
    redact_database_url,
    settings,
)
from app.db import database as db_module


def _clear_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("CORS_ORIGINS", raising=False)


def _strong_secret() -> str:
    return secrets.token_urlsafe(48)


def test_sqlite_relative_path_resolves_identically_from_repo_root_and_backend(
    monkeypatch: pytest.MonkeyPatch,
):
    _clear_env(monkeypatch)
    monkeypatch.chdir(PROJECT_ROOT)
    from_root = Settings(_env_file=None, environment="development", database_url="sqlite:///./financebot.db")

    monkeypatch.chdir(BACKEND_DIR)
    from_backend = Settings(_env_file=None, environment="development", database_url="sqlite:///./financebot.db")

    from_plain = Settings(_env_file=None, environment="development", database_url="sqlite:///financebot.db")

    assert from_root.database_url == DEFAULT_DB_URL
    assert from_backend.database_url == DEFAULT_DB_URL
    assert from_plain.database_url == DEFAULT_DB_URL
    assert from_root.database_url == from_backend.database_url
    assert from_root.database_url.endswith(f"/{DEFAULT_DB_PATH.as_posix().lstrip('/')}")

    # Query params are preserved while path is resolved relative to BACKEND_DIR
    with_query = Settings(
        _env_file=None,
        environment="development",
        database_url="sqlite:///./financebot.db?mode=ro",
    )
    assert with_query.database_url == f"{DEFAULT_DB_URL}?mode=ro"


def test_absolute_and_memory_sqlite_urls_are_preserved(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    _clear_env(monkeypatch)
    abs_db = (tmp_path / "custom.db").resolve()
    abs_url = f"sqlite:///{abs_db.as_posix()}"
    cfg_abs = Settings(_env_file=None, environment="development", database_url=abs_url)
    assert cfg_abs.database_url == abs_url

    cfg_mem = Settings(_env_file=None, environment="development", database_url="sqlite:///:memory:")
    assert cfg_mem.database_url == "sqlite:///:memory:"

    cfg_plain_mem = Settings(_env_file=None, environment="development", database_url="sqlite://")
    assert cfg_plain_mem.database_url == "sqlite://"

    cfg_win = Settings(_env_file=None, environment="development", database_url="sqlite:///C:/data/finance.db")
    assert cfg_win.database_url == "sqlite:///C:/data/finance.db"


def test_postgresql_urls_normalized_and_recognized(monkeypatch: pytest.MonkeyPatch):
    _clear_env(monkeypatch)
    jwt_sec = _strong_secret()
    c1 = Settings(
        _env_file=None,
        environment="production",
        jwt_secret_key=jwt_sec,
        database_url="postgres://appuser:s3cr3tVal@db.example.internal:5432/financebot",
        cors_origins="https://app.example.com",
    )
    assert c1.database_url == "postgresql+psycopg://appuser:s3cr3tVal@db.example.internal:5432/financebot"
    assert c1.is_sqlite_database is False
    assert "s3cr3tVal" not in repr(c1)

    c2 = Settings(
        _env_file=None,
        environment="production",
        jwt_secret_key=jwt_sec,
        database_url="postgresql://appuser:s3cr3tVal@db.example.internal:5432/financebot?sslmode=require",
        cors_origins="https://app.example.com",
    )
    assert c2.database_url == (
        "postgresql+psycopg://appuser:s3cr3tVal@db.example.internal:5432/financebot?sslmode=require"
    )

    c3 = Settings(
        _env_file=None,
        environment="production",
        jwt_secret_key=jwt_sec,
        database_url="postgresql+psycopg://appuser:s3cr3tVal@db.example.internal:5432/financebot",
        cors_origins="https://app.example.com",
    )
    assert c3.database_url.startswith("postgresql+psycopg://")


def test_postgresql_engine_uses_pooling_and_no_sqlite_connect_args(monkeypatch: pytest.MonkeyPatch):
    captured: dict = {}

    def fake_create_engine(url: str, **kwargs):
        captured["url"] = url
        captured["kwargs"] = kwargs
        return SimpleNamespace(url=url, kwargs=kwargs)

    monkeypatch.setattr(db_module, "create_engine", fake_create_engine)
    db_module._build_engine("postgresql+psycopg://appuser:dummy@db.example.internal:5432/financebot")

    assert "connect_args" not in captured["kwargs"]
    assert captured["kwargs"]["pool_pre_ping"] is True
    assert captured["kwargs"]["pool_size"] >= 1
    assert captured["kwargs"]["max_overflow"] >= 0
    assert captured["kwargs"]["pool_recycle"] >= 60
    assert captured["kwargs"]["pool_timeout"] >= 5


def test_failed_postgresql_connection_never_falls_back_to_sqlite(monkeypatch: pytest.MonkeyPatch):
    calls: list[str] = []

    def failing_create_engine(url: str, **_kwargs):
        calls.append(url)
        raise RuntimeError("connection refused")

    monkeypatch.setattr(db_module, "create_engine", failing_create_engine)
    with pytest.raises(RuntimeError, match="connection refused"):
        db_module._build_engine("postgresql+psycopg://appuser:dummy@db.example.internal:5432/financebot")

    # Exactly one attempt, never retried with sqlite://
    assert len(calls) == 1
    assert not calls[0].startswith("sqlite")


def test_production_rejects_missing_empty_sqlite_and_invalid_database_url(monkeypatch: pytest.MonkeyPatch):
    _clear_env(monkeypatch)
    jwt_sec = _strong_secret()

    # Empty / whitespace / missing (defaults to sqlite in field -> rejected in prod)
    for bad_url in (
        "",
        "   ",
        "sqlite:///./financebot.db",
        "sqlite:////tmp/prod.db",
        "mysql://appuser:myPass99@db.example.internal:3306/financebot",
        "postgresql://USER:PASSWORD@HOST:5432/DATABASE",
        "not-a-valid-url",
        "postgresql://appuser:myPass99@/nohost",
    ):
        with pytest.raises(RuntimeError) as exc:
            Settings(
                _env_file=None,
                environment="production",
                jwt_secret_key=jwt_sec,
                database_url=bad_url,
            )
        assert "myPass99" not in str(exc.value)
        assert "PASSWORD" not in str(exc.value) or "placeholder" in str(exc.value).lower()


def test_redact_database_url_masks_passwords():
    raw = "postgresql+psycopg://appuser:Sup3rS3cret%40Pass@db.example.internal:5432/financebot?sslmode=require"
    redacted = redact_database_url(raw)
    assert "Sup3rS3cret" not in redacted
    assert "%40Pass" not in redacted
    assert "db.example.internal" in redacted
    assert redact_database_url("") == "<unset>"
    assert redact_database_url("sqlite:///./financebot.db").startswith("sqlite:///")


def test_production_lifespan_skips_create_all(monkeypatch: pytest.MonkeyPatch):
    import app.main as main_module

    create_all_called = False

    def fake_create_all(**_kwargs):
        nonlocal create_all_called
        create_all_called = True

    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "jwt_secret_key", _strong_secret())
    monkeypatch.setattr(
        settings,
        "database_url",
        "postgresql+psycopg://appuser:dummy@db.example.internal:5432/financebot",
    )
    monkeypatch.setattr(settings, "cors_origins", "https://app.example.com")
    monkeypatch.setattr(main_module.Base.metadata, "create_all", fake_create_all)
    monkeypatch.setattr(main_module, "seed_default_merchant_rules", lambda _db: 0)

    class _DummySession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(main_module, "SessionLocal", lambda: _DummySession())

    with TestClient(main_module.app):
        pass

    assert create_all_called is False


def test_development_lifespan_runs_create_all(monkeypatch: pytest.MonkeyPatch):
    import app.main as main_module

    create_all_called = False

    def fake_create_all(**_kwargs):
        nonlocal create_all_called
        create_all_called = True

    monkeypatch.setattr(settings, "environment", "development")
    monkeypatch.setattr(main_module.Base.metadata, "create_all", fake_create_all)
    monkeypatch.setattr(main_module, "seed_default_merchant_rules", lambda _db: 0)

    class _DummySession:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(main_module, "SessionLocal", lambda: _DummySession())

    with TestClient(main_module.app):
        pass

    assert create_all_called is True


def test_alembic_env_uses_settings_database_url_and_escapes_percent():
    env_source = (BACKEND_DIR / "migrations" / "env.py").read_text(encoding="utf-8")
    assert "settings.database_url" in env_source
    assert "settings.validate_production_database()" in env_source
    assert '.replace("%", "%%")' in env_source
    # Ensure raw passwords are never printed or logged in migrations/env.py
    assert "print(" not in env_source
