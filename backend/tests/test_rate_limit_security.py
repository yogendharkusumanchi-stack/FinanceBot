from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.rate_limit import _client_identifier, _extract_client_ip, rate_limiter
from app.core import redis_client


def _fake_request(peer_host: str, headers: dict[str, str] | None = None):
    return SimpleNamespace(
        client=SimpleNamespace(host=peer_host),
        headers=headers or {},
    )


def test_untrusted_peer_ignores_forged_x_forwarded_for(monkeypatch):
    monkeypatch.setattr(settings, "trust_proxy_headers", False)
    monkeypatch.setattr(settings, "trusted_proxy_ips", "")

    req = _fake_request("203.0.113.10", {"X-Forwarded-For": "1.2.3.4"})
    assert _extract_client_ip(req) == "203.0.113.10"

    # Even if TRUSTED_PROXY_IPS is set, trust_proxy_headers=False still ignores header
    monkeypatch.setattr(settings, "trusted_proxy_ips", "203.0.113.10")
    assert _extract_client_ip(req) == "203.0.113.10"


def test_trusted_proxy_requires_matching_peer_and_parses_right_to_left(monkeypatch):
    monkeypatch.setattr(settings, "trust_proxy_headers", True)
    monkeypatch.setattr(settings, "trusted_proxy_ips", "10.0.0.0/8")
    monkeypatch.setattr(settings, "trusted_proxy_hop_count", 1)

    # Untrusted peer cannot spoof even when trust_proxy_headers=True
    untrusted_req = _fake_request("198.51.100.5", {"X-Forwarded-For": "8.8.8.8"})
    assert _extract_client_ip(untrusted_req) == "198.51.100.5"

    # Trusted proxy with client-prepended spoofed IP: MUST pick right-most real hop, not index 0!
    trusted_req = _fake_request("10.0.0.5", {"X-Forwarded-For": "9.9.9.9, 203.0.113.42"})
    assert _extract_client_ip(trusted_req) == "203.0.113.42"

    # Two trusted hops configured (e.g. CDN -> load balancer -> app)
    monkeypatch.setattr(settings, "trusted_proxy_hop_count", 2)
    two_hop_req = _fake_request("10.0.0.5", {"X-Forwarded-For": "9.9.9.9, 203.0.113.42, 10.0.0.9"})
    assert _extract_client_ip(two_hop_req) == "203.0.113.42"

    # Malformed X-Forwarded-For falls back safely to peer host
    bad_req = _fake_request("10.0.0.5", {"X-Forwarded-For": "not-an-ip"})
    assert _extract_client_ip(bad_req) == "10.0.0.5"

    # Empty TRUSTED_PROXY_IPS trusts nobody even if trust_proxy_headers=True
    monkeypatch.setattr(settings, "trusted_proxy_ips", "")
    assert _extract_client_ip(trusted_req) == "10.0.0.5"


def test_rotating_forged_xff_cannot_bypass_unauth_login_limit(client: TestClient, monkeypatch):
    rate_limiter.clear()
    monkeypatch.setattr(settings, "trust_proxy_headers", False)
    monkeypatch.setattr(settings, "rate_limit_auth_per_minute", 2)

    r1 = client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "wrong"},
        headers={"X-Forwarded-For": "1.1.1.1"},
    )
    r2 = client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "wrong"},
        headers={"X-Forwarded-For": "2.2.2.2"},
    )
    r3 = client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "wrong"},
        headers={"X-Forwarded-For": "3.3.3.3"},
    )
    assert r1.status_code == 401
    assert r2.status_code == 401
    assert r3.status_code == 429
    assert "Retry-After" in r3.headers
    rate_limiter.clear()


def test_rotating_forged_xff_cannot_bypass_register_limit(client: TestClient, monkeypatch):
    rate_limiter.clear()
    monkeypatch.setattr(settings, "trust_proxy_headers", False)
    monkeypatch.setattr(settings, "rate_limit_auth_per_minute", 2)

    assert client.post(
        "/auth/register",
        json={"email": "rl1@example.com", "password": "Password123!"},
        headers={"X-Forwarded-For": "11.11.11.11"},
    ).status_code == 201
    assert client.post(
        "/auth/register",
        json={"email": "rl2@example.com", "password": "Password123!"},
        headers={"X-Forwarded-For": "22.22.22.22"},
    ).status_code == 201
    blocked = client.post(
        "/auth/register",
        json={"email": "rl3@example.com", "password": "Password123!"},
        headers={"X-Forwarded-For": "33.33.33.33"},
    )
    assert blocked.status_code == 429
    rate_limiter.clear()


def test_authenticated_endpoints_key_by_verified_user_id(
    client: TestClient,
    auth_headers: dict[str, str],
    second_auth_headers: dict[str, str],
    monkeypatch,
):
    rate_limiter.clear()
    monkeypatch.setattr(settings, "trust_proxy_headers", False)
    monkeypatch.setattr(settings, "rate_limit_export_per_minute", 2)

    # Alice hits export limit despite rotating forged X-Forwarded-For headers
    assert client.get("/exports/budgets", headers={**auth_headers, "X-Forwarded-For": "4.4.4.4"}).status_code == 200
    assert client.get("/exports/budgets", headers={**auth_headers, "X-Forwarded-For": "5.5.5.5"}).status_code == 200
    alice_blocked = client.get("/exports/budgets", headers={**auth_headers, "X-Forwarded-For": "6.6.6.6"})
    assert alice_blocked.status_code == 429

    # Bob has an independent user-specific bucket on the SAME client IP!
    bob_ok = client.get("/exports/budgets", headers=second_auth_headers)
    assert bob_ok.status_code == 200

    # Forged/invalid JWT falls back to ip:<peer>, NOT a fake user bucket
    fake_req = _fake_request("203.0.113.9", {"Authorization": "Bearer not.a.real.jwt", "X-Forwarded-For": "7.7.7.7"})
    assert _client_identifier(fake_req, prefer_user=True) == "ip:203.0.113.9"
    rate_limiter.clear()


def test_redis_and_memory_rate_limiter_paths(monkeypatch):
    rate_limiter.clear()

    class FakeRedis:
        def __init__(self):
            self.counts: dict[str, int] = {}

        def incr(self, key: str) -> int:
            self.counts[key] = self.counts.get(key, 0) + 1
            return self.counts[key]

        def expire(self, key: str, _seconds: int) -> bool:
            return True

        def ttl(self, _key: str) -> int:
            return 42

    fake = FakeRedis()
    monkeypatch.setattr("app.core.rate_limit.get_redis_client", lambda: fake)
    assert rate_limiter.check("export:user:1", limit=2, window_seconds=60) == (True, 0)
    assert rate_limiter.check("export:user:1", limit=2, window_seconds=60) == (True, 0)
    assert rate_limiter.check("export:user:1", limit=2, window_seconds=60) == (False, 42)

    # Fallback when Redis raises or returns None
    monkeypatch.setattr("app.core.rate_limit.get_redis_client", lambda: None)
    rate_limiter.clear()
    assert rate_limiter.check("auth:ip:127.0.0.1", limit=1, window_seconds=60) == (True, 0)
    allowed, retry_after = rate_limiter.check("auth:ip:127.0.0.1", limit=1, window_seconds=60)
    assert allowed is False and retry_after >= 1
    rate_limiter.clear()
    _ = redis_client  # silence unused check
