"""Optional Redis client wrapper with graceful local fallback.

When REDIS_URL is configured AND the `redis` Python package is installed AND the
Redis server responds to ping(), Redis is used for assistant context storage and
API rate limiting. Otherwise the application safely falls back to thread-safe
in-memory storage without crashing local development.
"""
from __future__ import annotations

import logging
from threading import Lock
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)

_lock = Lock()
_client: Any = None
_checked_url: str | None = None
_available: bool = False


def get_redis_client() -> Any | None:
    """Return a live Redis client if configured and reachable, else None."""
    global _client, _checked_url, _available

    url = (settings.redis_url or "").strip()
    if not url:
        return None

    with _lock:
        if _checked_url == url:
            return _client if _available else None
        _checked_url = url
        try:
            import redis  # type: ignore[import-not-found]

            client = redis.Redis.from_url(
                url,
                decode_responses=True,
                socket_connect_timeout=1.5,
                socket_timeout=1.5,
            )
            client.ping()
            _client = client
            _available = True
            logger.info("Connected to Redis backend for rate limiting and context storage.")
            return _client
        except ImportError:
            logger.warning("REDIS_URL is set, but 'redis' package is not installed; using in-memory fallback.")
        except Exception as exc:
            logger.warning("Redis unavailable (%s); falling back to in-memory storage.", type(exc).__name__)
        _client = None
        _available = False
        return None


def redis_backend_status() -> str:
    if not (settings.redis_url or "").strip():
        return "in_memory (REDIS_URL not configured)"
    return "redis" if get_redis_client() is not None else "in_memory_fallback (Redis unreachable)"


def reset_redis_cache() -> None:
    global _client, _checked_url, _available
    with _lock:
        _client = None
        _checked_url = None
        _available = False
