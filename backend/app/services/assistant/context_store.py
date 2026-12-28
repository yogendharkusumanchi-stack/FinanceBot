from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from threading import Lock

from app.core.config import settings
from app.core.redis_client import get_redis_client, mark_redis_unavailable
from app.services.assistant.date_parser import PeriodRange

logger = logging.getLogger(__name__)

CONTEXT_TTL_SECONDS = settings.assistant_context_ttl_seconds


@dataclass
class ConversationContext:
    intent: str | None = None
    category: str | None = None
    subcategory: str | None = None
    merchant: str | None = None
    period: PeriodRange | None = None
    transaction_type: str | None = None
    updated_at: datetime | None = None


def _serialize(ctx: ConversationContext) -> str:
    return json.dumps(
        {
            "intent": ctx.intent,
            "category": ctx.category,
            "subcategory": ctx.subcategory,
            "merchant": ctx.merchant,
            "transaction_type": ctx.transaction_type,
            "period": (
                {
                    "label": ctx.period.label,
                    "start_date": ctx.period.start_date.isoformat() if ctx.period.start_date else None,
                    "end_date": ctx.period.end_date.isoformat() if ctx.period.end_date else None,
                    "is_explicit": ctx.period.is_explicit,
                }
                if ctx.period
                else None
            ),
            "updated_at": (ctx.updated_at or datetime.now(timezone.utc)).isoformat(),
        }
    )


def _deserialize(raw: str) -> ConversationContext | None:
    try:
        data = json.loads(raw)
        p_raw = data.get("period")
        period = (
            PeriodRange(
                label=str(p_raw["label"]),
                start_date=date.fromisoformat(p_raw["start_date"]) if p_raw.get("start_date") else None,
                end_date=date.fromisoformat(p_raw["end_date"]) if p_raw.get("end_date") else None,
                is_explicit=bool(p_raw.get("is_explicit", True)),
            )
            if p_raw
            else None
        )
        updated = (
            datetime.fromisoformat(data["updated_at"])
            if data.get("updated_at")
            else datetime.now(timezone.utc)
        )
        return ConversationContext(
            intent=data.get("intent"),
            category=data.get("category"),
            subcategory=data.get("subcategory"),
            merchant=data.get("merchant"),
            period=period,
            transaction_type=data.get("transaction_type"),
            updated_at=updated,
        )
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None


class ContextStore:
    """Per-user TTL conversation context store backed by Redis when configured, else memory."""

    def __init__(self, ttl_seconds: int = CONTEXT_TTL_SECONDS) -> None:
        self._ttl_seconds = ttl_seconds
        self._ttl = timedelta(seconds=ttl_seconds)
        self._store: dict[tuple[int, str], ConversationContext] = {}
        self._lock = Lock()

    def _key(self, owner_id: int, session_id: str) -> tuple[int, str]:
        return (owner_id, (session_id or "default").strip()[:120])

    def _redis_key(self, owner_id: int, session_id: str) -> str:
        safe_sid = (session_id or "default").strip()[:120]
        return f"ctx:u:{owner_id}:s:{safe_sid}"

    def get(self, owner_id: int, session_id: str) -> ConversationContext | None:
        redis = get_redis_client()
        if redis is not None:
            try:
                raw = redis.get(self._redis_key(owner_id, session_id))
                return _deserialize(raw) if raw else None
            except Exception as exc:
                logger.warning(
                    "Redis context get failed (%s); falling back to process-local memory.",
                    type(exc).__name__,
                )
                mark_redis_unavailable(exc, failed_client=redis)

        key = self._key(owner_id, session_id)
        now = datetime.now(timezone.utc)
        with self._lock:
            ctx = self._store.get(key)
            if ctx is None:
                return None
            if ctx.updated_at and (now - ctx.updated_at) > self._ttl:
                del self._store[key]
                return None
            return ctx

    def set(self, owner_id: int, session_id: str, ctx: ConversationContext) -> None:
        ctx.updated_at = datetime.now(timezone.utc)
        redis = get_redis_client()
        if redis is not None:
            try:
                redis.setex(self._redis_key(owner_id, session_id), self._ttl_seconds, _serialize(ctx))
                return
            except Exception as exc:
                logger.warning(
                    "Redis context set failed (%s); falling back to process-local memory.",
                    type(exc).__name__,
                )
                mark_redis_unavailable(exc, failed_client=redis)

        key = self._key(owner_id, session_id)
        with self._lock:
            self._store[key] = ctx

    def clear(self, owner_id: int, session_id: str | None = None) -> None:
        redis = get_redis_client()
        if redis is not None:
            try:
                if session_id is None:
                    pattern = f"ctx:u:{owner_id}:s:*"
                    keys = list(redis.scan_iter(match=pattern))
                    if keys:
                        redis.delete(*keys)
                else:
                    redis.delete(self._redis_key(owner_id, session_id))
            except Exception as exc:
                logger.warning(
                    "Redis context clear failed (%s); clearing process-local memory.",
                    type(exc).__name__,
                )
                mark_redis_unavailable(exc, failed_client=redis)

        with self._lock:
            if session_id is None:
                keys = [k for k in self._store if k[0] == owner_id]
                for k in keys:
                    del self._store[k]
            else:
                self._store.pop(self._key(owner_id, session_id), None)


conversation_context_store = ContextStore()
