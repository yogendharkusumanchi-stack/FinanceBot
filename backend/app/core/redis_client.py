"""Optional Redis client wrapper with timeouts, retry cooldown, and graceful fallback.

When REDIS_URL is configured AND the `redis` Python package is installed AND the
Redis server responds to ping(), Redis is used for shared assistant context storage
and distributed API rate limiting across workers/instances. Otherwise the application
safely falls back to thread-safe, process-local in-memory storage.

Security & availability notes:
- Credentials and complete REDIS_URL values are never written to logs.
- Finite connect/socket timeouts prevent Redis outages from blocking API requests.
- Failed connections enter a cooldown window before retrying so outages neither stall
  every request nor permanently disable Redis for the process lifetime.
- When degraded to in-memory fallback, rate limits are enforced per worker process
  (NOT shared across multiple backend instances).
"""
from __future__ import annotations

import logging
import time
from threading import Lock
from typing import Any
from urllib.parse import urlsplit

from app.core.config import redact_redis_url, settings

logger = logging.getLogger(__name__)

_lock = Lock()
_client: Any = None
_checked_url: str | None = None
_available: bool = False
_last_failure_at: float | None = None
_last_failure_reason: str = "Redis unreachable"


def _is_valid_redis_url(url: str) -> bool:
    if "<" in url or ">" in url:
        return False
    try:
        parsed = urlsplit(url)
        _ = parsed.port
        return parsed.scheme.lower() in ("redis", "rediss") and bool(parsed.hostname)
    except ValueError:
        return False


def _close_client_quietly(client: Any) -> None:
    """Best-effort close/disconnect for a failed or discarded Redis client."""
    if client is None:
        return
    try:
        close_fn = getattr(client, "close", None)
        if callable(close_fn):
            close_fn()
    except Exception as exc:
        logger.debug("Redis client close ignored (%s).", type(exc).__name__)
    try:
        pool = getattr(client, "connection_pool", None)
        disconnect_fn = getattr(pool, "disconnect", None) if pool is not None else None
        if callable(disconnect_fn):
            disconnect_fn()
    except Exception as exc:
        logger.debug("Redis pool disconnect ignored (%s).", type(exc).__name__)


def get_redis_client() -> Any | None:
    """Return a live Redis client if configured and reachable, else None."""
    global _client, _checked_url, _available, _last_failure_at, _last_failure_reason

    url = (settings.redis_url or "").strip()
    if not url:
        return None

    cooldown = max(0.0, float(settings.redis_retry_cooldown_seconds))
    now = time.monotonic()
    failed_client: Any = None
    previous_client: Any = None

    with _lock:
        if _checked_url == url:
            if _available and _client is not None:
                return _client
            if _last_failure_at is not None and (now - _last_failure_at) < cooldown:
                return None

        _checked_url = url
        result_client: Any = None
        if not _is_valid_redis_url(url):
            previous_client = _client
            _client = None
            _available = False
            _last_failure_at = now
            _last_failure_reason = "invalid REDIS_URL"
            logger.warning("REDIS_URL is invalid; falling back to in-memory storage.")
        else:
            candidate: Any = None
            try:
                import redis  # type: ignore[import-not-found]

                candidate = redis.Redis.from_url(
                    url,
                    decode_responses=True,
                    socket_connect_timeout=max(0.1, float(settings.redis_connect_timeout_seconds)),
                    socket_timeout=max(0.1, float(settings.redis_socket_timeout_seconds)),
                    retry_on_timeout=False,
                    health_check_interval=30,
                )
                candidate.ping()
                previous_client = _client if _client is not candidate else None
                _client = candidate
                _available = True
                _last_failure_at = None
                _last_failure_reason = ""
                logger.info(
                    "Connected to Redis backend (%s) for shared rate limiting and context storage.",
                    redact_redis_url(url),
                )
                result_client = _client
            except ImportError:
                previous_client = _client
                _client = None
                _available = False
                _last_failure_at = now
                _last_failure_reason = "redis package not installed"
                logger.warning(
                    "REDIS_URL is set, but 'redis' package is not installed; using process-local in-memory fallback."
                )
            except Exception as exc:
                failed_client = candidate
                previous_client = _client
                _client = None
                _available = False
                _last_failure_at = now
                _last_failure_reason = "Redis unreachable"
                logger.warning(
                    "Redis unavailable (%s); falling back to process-local in-memory storage.",
                    type(exc).__name__,
                )

    _close_client_quietly(previous_client)
    _close_client_quietly(failed_client)
    return result_client


def mark_redis_unavailable(
    exc: BaseException | None = None,
    failed_client: Any = None,
) -> bool:
    """Invalidate the cached Redis client and start cooldown after a runtime error.

    If `failed_client` is provided and does not match the currently registered client
    instance, the current healthy client is preserved and False is returned.
    """
    global _client, _available, _last_failure_at, _last_failure_reason
    stale_client: Any = None
    with _lock:
        if failed_client is not None and _client is not failed_client:
            return False
        stale_client = _client
        if _available or _client is not None:
            logger.warning(
                "Redis runtime failure (%s); degrading to process-local in-memory fallback.",
                type(exc).__name__ if exc is not None else "unknown",
            )
        _client = None
        _available = False
        _last_failure_at = time.monotonic()
        _last_failure_reason = "Redis unreachable"

    _close_client_quietly(stale_client)
    return True


def redis_backend_status() -> str:
    if not (settings.redis_url or "").strip():
        return "in_memory (REDIS_URL not configured)"
    if get_redis_client() is not None:
        return "redis"
    reason = _last_failure_reason or "Redis unreachable"
    return f"in_memory_fallback ({reason})"


def reset_redis_cache() -> None:
    global _client, _checked_url, _available, _last_failure_at, _last_failure_reason
    stale_client: Any = None
    with _lock:
        stale_client = _client
        _client = None
        _checked_url = None
        _available = False
        _last_failure_at = None
        _last_failure_reason = "Redis unreachable"
    _close_client_quietly(stale_client)
