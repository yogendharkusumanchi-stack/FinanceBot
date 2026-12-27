"""Configurable API rate limiting with optional Redis backing and in-memory fallback."""
from __future__ import annotations

import time
from collections import deque
from threading import Lock
from typing import Callable

from fastapi import HTTPException, Request, status

from app.core.config import settings
from app.core.redis_client import get_redis_client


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
            count = int(client.incr(redis_key))
            if count == 1:
                client.expire(redis_key, window_seconds)
            if count > limit:
                ttl = int(client.ttl(redis_key) or window_seconds)
                return False, max(1, ttl)
            return True, 0
        except Exception:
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


def _client_identifier(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else "unknown"


def rate_limit_dependency(scope: str, limit_getter: Callable[[], int]) -> Callable[[Request], None]:
    def _enforce(request: Request) -> None:
        if not settings.rate_limit_enabled:
            return
        limit = max(1, int(limit_getter()))
        window = max(1, int(settings.rate_limit_window_seconds))
        ident = _client_identifier(request)
        key = f"{scope}:{ident}"
        allowed, retry_after = rate_limiter.check(key, limit, window)
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded for {scope}. Please retry in {retry_after} seconds.",
                headers={"Retry-After": str(retry_after)},
            )

    return _enforce


limit_auth = rate_limit_dependency("auth", lambda: settings.rate_limit_auth_per_minute)
limit_assistant = rate_limit_dependency("assistant", lambda: settings.rate_limit_assistant_per_minute)
limit_categorize = rate_limit_dependency("categorize", lambda: settings.rate_limit_categorize_per_minute)
limit_export = rate_limit_dependency("export", lambda: settings.rate_limit_export_per_minute)
