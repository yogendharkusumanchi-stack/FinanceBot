from __future__ import annotations

import importlib.util
import logging
import secrets

import pytest
from fastapi.testclient import TestClient

from app.core.config import BACKEND_DIR, Settings, redact_redis_url, settings
from app.core.rate_limit import SlidingWindowRateLimiter, rate_limiter
from app.core.redis_client import (
    get_redis_client,
    mark_redis_unavailable,
    redis_backend_status,
    reset_redis_cache,
)
from app.services.assistant.context_store import ContextStore, ConversationContext


def _clear_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REDIS_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("CORS_ORIGINS", raising=False)


def _prod_base() -> dict[str, str]:
    return {
        "environment": "production",
        "jwt_secret_key": secrets.token_urlsafe(48),
        "database_url": "postgresql+psycopg://db.internal:5432/financebot",
        "cors_origins": "https://app.example.com",
    }


def test_redis_dependency_installed_and_declared():
    assert importlib.util.find_spec("redis") is not None
    req_text = (BACKEND_DIR / "requirements.txt").read_text(encoding="utf-8")
    assert any(line.strip().startswith("redis==") for line in req_text.splitlines())


def test_redis_url_validation_and_redaction(monkeypatch: pytest.MonkeyPatch):
    _clear_env(monkeypatch)
    secret_pw = "UltraSecretRedisPw99"
    valid_url = f"rediss://default:{secret_pw}@cache.example.internal:6380/0"

    cfg = Settings(_env_file=None, **_prod_base(), redis_url=valid_url)
    assert secret_pw not in repr(cfg)

    redacted = redact_redis_url(valid_url)
    assert secret_pw not in redacted
    assert "cache.example.internal:6380/0" in redacted
    assert redacted == "rediss://***@cache.example.internal:6380/0"
    assert redact_redis_url(None) == "<unset>"
    assert redact_redis_url("http://not-redis") == "<invalid-redis-url>"

    for bad_url in (
        "http://cache.example.internal:6379/0",
        "rediss://:6379/0",
        f"rediss://default:{secret_pw}@cache.example.internal:badport/0",
        "rediss://USER:<PASSWORD>@cache.example.internal:6379/0",
        "rediss://USER:PASSWORD@HOST:6379/0",
        "rediss://default:realpw123@HOST:6379/0",
        "rediss://default:PASSWORD@cache.example.internal:6379/0",
    ):
        with pytest.raises(RuntimeError) as exc:
            Settings(_env_file=None, **_prod_base(), redis_url=bad_url)
        assert secret_pw not in str(exc.value)

    # Valid real/private internal Redis hostnames must be accepted
    for ok_url in (
        "redis://red-c9x123456:6379/0",
        "redis://redis.internal:6379/0",
        f"rediss://svc:{secret_pw}@my-cache.example.com:6380/2",
    ):
        cfg_ok = Settings(_env_file=None, **_prod_base(), redis_url=ok_url)
        assert secret_pw not in repr(cfg_ok)

    with pytest.raises(RuntimeError):
        Settings(_env_file=None, **_prod_base(), redis_url=valid_url, redis_socket_timeout_seconds=0)
    with pytest.raises(RuntimeError):
        Settings(_env_file=None, **_prod_base(), redis_url=valid_url, redis_retry_cooldown_seconds=-1)


def test_redis_client_sets_timeouts_and_redacts_logs(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    import redis as redis_pkg

    reset_redis_cache()
    captured: dict = {}
    pw = "LogLeakCheckPw88"
    url = f"rediss://svc:{pw}@redis.example.internal:6380/0"

    class _FakeClient:
        def ping(self) -> bool:
            return True

    def fake_from_url(given_url: str, **kwargs):
        captured["url"] = given_url
        captured["kwargs"] = kwargs
        return _FakeClient()

    monkeypatch.setattr(settings, "redis_url", url)
    monkeypatch.setattr(settings, "redis_connect_timeout_seconds", 1.2)
    monkeypatch.setattr(settings, "redis_socket_timeout_seconds", 1.8)
    monkeypatch.setattr(redis_pkg.Redis, "from_url", fake_from_url)

    with caplog.at_level(logging.INFO):
        client = get_redis_client()
        assert client is not None
        assert redis_backend_status() == "redis"

    assert captured["kwargs"]["socket_connect_timeout"] == 1.2
    assert captured["kwargs"]["socket_timeout"] == 1.8
    assert captured["kwargs"]["retry_on_timeout"] is False
    assert captured["kwargs"]["health_check_interval"] == 30
    assert pw not in caplog.text
    reset_redis_cache()


def test_redis_retry_cooldown_and_recovery(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    import redis as redis_pkg

    reset_redis_cache()
    clock = {"t": 100.0}
    attempts = {"n": 0}
    should_succeed = {"ok": False}

    class _FakeClient:
        def ping(self) -> bool:
            if not should_succeed["ok"]:
                raise TimeoutError("timed out connecting to secret@host")
            return True

    def fake_from_url(_url: str, **_kwargs):
        attempts["n"] += 1
        return _FakeClient()

    monkeypatch.setattr("app.core.redis_client.time.monotonic", lambda: clock["t"])
    monkeypatch.setattr(settings, "redis_url", "rediss://u:SuperHiddenPw@redis.example.internal:6380/0")
    monkeypatch.setattr(settings, "redis_retry_cooldown_seconds", 30.0)
    monkeypatch.setattr(redis_pkg.Redis, "from_url", fake_from_url)

    with caplog.at_level(logging.WARNING):
        assert get_redis_client() is None
        assert redis_backend_status() == "in_memory_fallback (Redis unreachable)"
        # Within cooldown: must NOT hammer Redis again
        assert get_redis_client() is None
        assert attempts["n"] == 1

        # After cooldown elapses and Redis recovers: reconnects cleanly!
        clock["t"] += 31.0
        should_succeed["ok"] = True
        assert get_redis_client() is not None
        assert redis_backend_status() == "redis"
        assert attempts["n"] == 2

    assert "SuperHiddenPw" not in caplog.text
    reset_redis_cache()


def test_invalid_redis_url_status_without_crashing(monkeypatch: pytest.MonkeyPatch):
    reset_redis_cache()
    monkeypatch.setattr(settings, "redis_url", "http://bad-scheme.example.com")
    assert get_redis_client() is None
    assert redis_backend_status() == "in_memory_fallback (invalid REDIS_URL)"
    reset_redis_cache()


def test_shared_redis_lua_rate_limiter_across_instances(monkeypatch: pytest.MonkeyPatch):
    class SharedFakeRedis:
        def __init__(self):
            self.counts: dict[str, int] = {}
            self.ttls: dict[str, int] = {}

        def eval(self, _script: str, _numkeys: int, key: str, window_seconds: int):
            count = self.counts.get(key, 0) + 1
            self.counts[key] = count
            if count == 1 or self.ttls.get(key, -1) < 0:
                self.ttls[key] = int(window_seconds)
            return [count, self.ttls[key]]

    shared = SharedFakeRedis()
    monkeypatch.setattr("app.core.rate_limit.get_redis_client", lambda: shared)

    worker_a = SlidingWindowRateLimiter()
    worker_b = SlidingWindowRateLimiter()

    assert worker_a.check("auth:ip:203.0.113.5", limit=2, window_seconds=60) == (True, 0)
    assert worker_b.check("auth:ip:203.0.113.5", limit=2, window_seconds=60) == (True, 0)
    assert worker_a.check("auth:ip:203.0.113.5", limit=2, window_seconds=60) == (False, 60)


def test_non_eval_fallback_repairs_missing_ttl_and_handles_runtime_error(monkeypatch: pytest.MonkeyPatch):
    class LegacyFakeRedis:
        def __init__(self):
            self.counts: dict[str, int] = {}
            self.expired: list[tuple[str, int]] = []

        def incr(self, key: str) -> int:
            self.counts[key] = self.counts.get(key, 0) + 1
            return self.counts[key]

        def ttl(self, _key: str) -> int:
            return -1  # simulate orphaned key with no expiry

        def expire(self, key: str, seconds: int) -> bool:
            self.expired.append((key, seconds))
            return True

    fake = LegacyFakeRedis()
    monkeypatch.setattr("app.core.rate_limit.get_redis_client", lambda: fake)
    limiter = SlidingWindowRateLimiter()
    assert limiter.check("export:user:7", limit=1, window_seconds=60) == (True, 0)
    assert limiter.check("export:user:7", limit=1, window_seconds=60) == (False, 60)
    assert fake.expired == [("rl:export:user:7", 60), ("rl:export:user:7", 60)]

    # Runtime Redis error degrades cleanly to memory and marks Redis unavailable
    degraded = {"called": False}

    class BrokenRedis:
        def eval(self, *_args):
            raise ConnectionError("redis dropped")

    broken_client = BrokenRedis()

    monkeypatch.setattr("app.core.rate_limit.get_redis_client", lambda: broken_client)
    monkeypatch.setattr(
        "app.core.rate_limit.mark_redis_unavailable",
        lambda _exc=None, failed_client=None: degraded.__setitem__("called", failed_client is broken_client),
    )
    assert limiter.check("export:user:8", limit=1, window_seconds=60) == (True, 0)
    assert degraded["called"] is True


def test_context_store_redis_isolation_and_fallback(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    store: dict[str, str] = {}

    class FakeCtxRedis:
        def get(self, key: str):
            return store.get(key)

        def setex(self, key: str, _ttl: int, val: str):
            store[key] = val

        def delete(self, *keys: str):
            for k in keys:
                store.pop(k, None)

        def scan_iter(self, match: str):
            prefix = match.rstrip("*")
            return [k for k in list(store.keys()) if k.startswith(prefix)]

    monkeypatch.setattr("app.services.assistant.context_store.get_redis_client", lambda: FakeCtxRedis())
    cs = ContextStore(ttl_seconds=1800)
    cs.set(1, "sess-a", ConversationContext(intent="total_expenses", category="Food and Dining"))
    assert cs.get(1, "sess-a") is not None
    assert cs.get(1, "sess-a").category == "Food and Dining"
    assert cs.get(2, "sess-a") is None  # strict per-user isolation

    cs.clear(1, None)
    assert cs.get(1, "sess-a") is None

    # Runtime failure falls back cleanly to memory without exposing details
    class FailingCtxRedis:
        def setex(self, *_args):
            raise TimeoutError("socket timeout")

        def get(self, *_args):
            raise TimeoutError("socket timeout")

    monkeypatch.setattr("app.services.assistant.context_store.get_redis_client", lambda: FailingCtxRedis())
    monkeypatch.setattr(
        "app.services.assistant.context_store.mark_redis_unavailable",
        lambda _exc=None, failed_client=None: None,
    )
    with caplog.at_level(logging.WARNING):
        cs.set(9, "s1", ConversationContext(intent="total_income"))
        got = cs.get(9, "s1")
        assert got is not None and got.intent == "total_income"
    assert "Redis context" in caplog.text


def test_failed_ping_closes_client_and_handles_cleanup_errors(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    import redis as redis_pkg

    reset_redis_cache()
    events: list[str] = []
    pw = "CleanupSecretPw77"

    class _FakePool:
        def disconnect(self):
            events.append("disconnect")
            raise RuntimeError(f"disconnect boom {pw}")

    class _FailingPingClient:
        connection_pool = _FakePool()

        def ping(self):
            raise TimeoutError("ping timed out")

        def close(self):
            events.append("close")
            raise OSError(f"close boom {pw}")

    monkeypatch.setattr(settings, "redis_url", f"rediss://svc:{pw}@redis.example.internal:6380/0")
    monkeypatch.setattr(redis_pkg.Redis, "from_url", lambda *_a, **_kw: _FailingPingClient())

    with caplog.at_level(logging.WARNING):
        assert get_redis_client() is None

    assert events == ["close", "disconnect"]
    assert pw not in caplog.text
    reset_redis_cache()


def test_real_mark_redis_unavailable_cooldown_and_stale_client_identity(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    import redis as redis_pkg

    reset_redis_cache()
    clock = {"t": 500.0}
    closed: list[str] = []
    ping_attempts = {"n": 0}

    class _FakePool:
        def __init__(self, label: str):
            self._label = label

        def disconnect(self):
            closed.append(f"{self._label}:disconnect")

    class _TrackedClient:
        def __init__(self, label: str):
            self.label = label
            self.connection_pool = _FakePool(label)

        def ping(self):
            ping_attempts["n"] += 1
            return True

        def close(self):
            closed.append(f"{self.label}:close")

    old_client = _TrackedClient("old")
    new_client = _TrackedClient("new")
    queue = [old_client, new_client]

    monkeypatch.setattr("app.core.redis_client.time.monotonic", lambda: clock["t"])
    monkeypatch.setattr(settings, "redis_url", "rediss://svc:KeepPrivate@redis.example.internal:6380/0")
    monkeypatch.setattr(settings, "redis_retry_cooldown_seconds", 30.0)
    monkeypatch.setattr(redis_pkg.Redis, "from_url", lambda *_a, **_kw: queue.pop(0))

    # Install old_client, then invalidate it with the real mark_redis_unavailable()
    assert get_redis_client() is old_client
    with caplog.at_level(logging.WARNING):
        assert mark_redis_unavailable(ConnectionError("drop"), failed_client=old_client) is True
    assert closed == ["old:close", "old:disconnect"]
    assert "KeepPrivate" not in caplog.text

    # Cooldown is active: get_redis_client() does NOT reconnect yet
    assert get_redis_client() is None
    assert ping_attempts["n"] == 1
    assert redis_backend_status() == "in_memory_fallback (Redis unreachable)"

    # After cooldown expires, new_client is installed
    clock["t"] += 31.0
    assert get_redis_client() is new_client
    assert ping_attempts["n"] == 2

    # Late/stale error from old_client MUST NOT evict or close new_client!
    assert mark_redis_unavailable(TimeoutError("stale"), failed_client=old_client) is False
    assert get_redis_client() is new_client
    assert "new:close" not in closed
    assert "new:disconnect" not in closed

    # Resetting cache cleanly closes new_client
    reset_redis_cache()
    assert "new:close" in closed and "new:disconnect" in closed


def test_fastapi_testclient_uses_redis_lua_rate_limiting_and_preserves_security(
    client: TestClient,
    auth_headers: dict[str, str],
    second_auth_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
):
    rate_limiter.clear()

    class SharedLuaRedis:
        def __init__(self):
            self.counts: dict[str, int] = {}
            self.ttls: dict[str, int] = {}
            self.keys_seen: list[str] = []

        def eval(self, _script: str, _numkeys: int, key: str, window_seconds: int):
            self.keys_seen.append(key)
            count = self.counts.get(key, 0) + 1
            self.counts[key] = count
            if count == 1 or self.ttls.get(key, -1) < 0:
                self.ttls[key] = int(window_seconds)
            return [count, self.ttls[key]]

    shared = SharedLuaRedis()
    monkeypatch.setattr("app.core.rate_limit.get_redis_client", lambda: shared)
    monkeypatch.setattr(settings, "trust_proxy_headers", False)
    monkeypatch.setattr(settings, "rate_limit_export_per_minute", 2)
    monkeypatch.setattr(settings, "rate_limit_auth_per_minute", 2)

    # Authenticated endpoints: separate Redis user keys on the same IP
    assert client.get("/exports/budgets", headers={**auth_headers, "X-Forwarded-For": "1.1.1.1"}).status_code == 200
    assert client.get("/exports/budgets", headers={**auth_headers, "X-Forwarded-For": "2.2.2.2"}).status_code == 200
    alice_429 = client.get("/exports/budgets", headers={**auth_headers, "X-Forwarded-For": "3.3.3.3"})
    assert alice_429.status_code == 429
    assert int(alice_429.headers["Retry-After"]) >= 1

    # Bob still succeeds in his own user-scoped Redis bucket
    assert client.get("/exports/budgets", headers=second_auth_headers).status_code == 200

    export_keys = sorted({k for k in shared.keys_seen if k.startswith("rl:export:")})
    assert len(export_keys) == 2
    assert all(k.startswith("rl:export:user:") for k in export_keys)

    # Unauthenticated login stays IP-based and ignores forged X-Forwarded-For headers
    assert client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "wrong"},
        headers={"X-Forwarded-For": "10.1.1.1"},
    ).status_code == 401
    assert client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "wrong"},
        headers={"X-Forwarded-For": "10.2.2.2"},
    ).status_code == 401
    login_429 = client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "wrong"},
        headers={"X-Forwarded-For": "10.3.3.3"},
    )
    assert login_429.status_code == 429
    assert int(login_429.headers["Retry-After"]) >= 1

    auth_keys = {k for k in shared.keys_seen if k.startswith("rl:auth:")}
    assert len(auth_keys) == 1
    assert all(k.startswith("rl:auth:ip:") for k in auth_keys)
    rate_limiter.clear()
