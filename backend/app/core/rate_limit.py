"""Configurable API rate limiting with optional Redis backing and in-memory fallback.

Security notes:
- X-Forwarded-For is NEVER trusted unless TRUST_PROXY_HEADERS=true AND the direct
  connection peer IP matches an explicit entry/CIDR in TRUSTED_PROXY_IPS.
- When trusted proxy mode is enabled, X-Forwarded-For is parsed from right to left
  (skipping trusted proxy hops up to TRUSTED_PROXY_HOP_COUNT) so a client cannot
  spoof the left-most entry to bypass rate limits.
- Authenticated endpoints (assistant, categorize, exports) key on the verified
  JWT user ID when a valid Bearer token is present, falling back to the resolved
  client IP otherwise.
- Distributed limiting uses an atomic Redis Lua script (INCR + EXPIRE + TTL) when
  Redis is configured and reachable.
- Fail-open trade-off: if Redis becomes unreachable, requests degrade to process-local
  in-memory limiting rather than crashing the API. During an outage across N workers,
  effective throughput can reach up to N * limit until Redis recovers.
"""
from __future__ import annotations

import ipaddress
import logging
import time
from collections import deque
from threading import Lock
from typing import Callable

import jwt
from fastapi import HTTPException, Request, status

from app.core.config import settings
from app.core.redis_client import get_redis_client, mark_redis_unavailable

logger = logging.getLogger(__name__)

# Atomic fixed-window counter: increments key, sets expiry on creation (or repairs missing
# expiry if ttl < 0), and returns {count, ttl} in one round-trip.
_RATE_LIMIT_LUA = """
local current = redis.call("INCR", KEYS[1])
local window = tonumber(ARGV[1])
local ttl = redis.call("TTL", KEYS[1])
if current == 1 or ttl < 0 then
    redis.call("EXPIRE", KEYS[1], window)
    ttl = window
end
return {current, ttl}
"""


class SlidingWindowRateLimiter:
    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = {}
        self._lock = Lock()

    def clear(self) -> None:
        with self._lock:
            self._buckets.clear()

    def _check_redis(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        client = get_redis_client()
        if client is None:
            return self._check_memory(key, limit, window_seconds)
        redis_key = f"rl:{key}"
        try:
            eval_fn = getattr(client, "eval", None)
            if callable(eval_fn):
                result = eval_fn(_RATE_LIMIT_LUA, 1, redis_key, window_seconds)
                count = int(result[0])
                ttl = int(result[1])
            else:
                count = int(client.incr(redis_key))
                ttl = int(client.ttl(redis_key))
                if count == 1 or ttl < 0:
                    client.expire(redis_key, window_seconds)
                    ttl = window_seconds
            if count > limit:
                return False, max(1, ttl if ttl > 0 else window_seconds)
            return True, 0
        except Exception as exc:
            logger.warning(
                "Redis rate limiter error (%s); falling back to process-local memory.",
                type(exc).__name__,
            )
            mark_redis_unavailable(exc, failed_client=client)
            return self._check_memory(key, limit, window_seconds)

    def _check_memory(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            dq = self._buckets.setdefault(key, deque())
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= limit:
                retry_after = max(1, int(window_seconds - (now - dq[0])))
                return False, retry_after
            dq.append(now)
            return True, 0

    def check(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        return self._check_redis(key, limit, window_seconds)


rate_limiter = SlidingWindowRateLimiter()


def _parse_ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(value.strip())
    except ValueError:
        return None


def _is_trusted_proxy(peer_host: str) -> bool:
    if not settings.trust_proxy_headers:
        return False
    peer_ip = _parse_ip(peer_host)
    if peer_ip is None:
        return False
    networks = settings.trusted_proxy_networks
    if not networks:
        return False
    return any(peer_ip in net for net in networks)


def _extract_client_ip(request: Request) -> str:
    """Resolve client IP safely without blindly trusting X-Forwarded-For."""
    peer_host = request.client.host if request.client and request.client.host else "unknown"
    if not _is_trusted_proxy(peer_host):
        return peer_host

    header_val = request.headers.get("X-Forwarded-For", "")
    if not header_val:
        return peer_host

    # Parse right-to-left: proxies append the connecting address to the right.
    # Ignore malformed entries and never blindly take index 0 (client-controlled).
    hops = [part.strip() for part in header_val.split(",") if part.strip()]
    max_hops = max(1, int(settings.trusted_proxy_hop_count))
    trusted_nets = settings.trusted_proxy_networks

    inspected_hops = 0
    for raw_hop in reversed(hops):
        hop_ip = _parse_ip(raw_hop)
        if hop_ip is None:
            return peer_host
        inspected_hops += 1
        is_proxy_hop = any(hop_ip in net for net in trusted_nets)
        if not is_proxy_hop or inspected_hops >= max_hops:
            return str(hop_ip)

    return peer_host


def _verified_user_identifier(request: Request) -> str | None:
    """Return 'user:<id>' ONLY if request bears a valid, unexpired JWT."""
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return None
    token = auth_header[7:].strip()
    if not token:
        return None
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
        subject = payload.get("sub")
        if subject and str(subject).isdigit():
            return f"user:{subject}"
    except jwt.PyJWTError:
        return None
    return None


def _client_identifier(request: Request, prefer_user: bool = False) -> str:
    if prefer_user:
        user_ident = _verified_user_identifier(request)
        if user_ident is not None:
            return user_ident
    return f"ip:{_extract_client_ip(request)}"


def rate_limit_dependency(
    scope: str,
    limit_getter: Callable[[], int],
    prefer_user: bool = False,
) -> Callable[[Request], None]:
    def _enforce(request: Request) -> None:
        if not settings.rate_limit_enabled:
            return
        limit = max(1, int(limit_getter()))
        window = max(1, int(settings.rate_limit_window_seconds))
        ident = _client_identifier(request, prefer_user=prefer_user)
        key = f"{scope}:{ident}"
        allowed, retry_after = rate_limiter.check(key, limit, window)
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded for {scope}. Please retry in {retry_after} seconds.",
                headers={"Retry-After": str(retry_after)},
            )

    return _enforce


limit_auth = rate_limit_dependency("auth", lambda: settings.rate_limit_auth_per_minute, prefer_user=False)
limit_assistant = rate_limit_dependency("assistant", lambda: settings.rate_limit_assistant_per_minute, prefer_user=True)
limit_categorize = rate_limit_dependency("categorize", lambda: settings.rate_limit_categorize_per_minute, prefer_user=True)
limit_export = rate_limit_dependency("export", lambda: settings.rate_limit_export_per_minute, prefer_user=True)
