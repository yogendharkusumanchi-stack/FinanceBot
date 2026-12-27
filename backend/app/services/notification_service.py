from __future__ import annotations

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.phase6 import Notification


def create_notification_once(
    db: Session,
    owner_id: int,
    notif_type: str,
    title: str,
    message: str,
    dedupe_key: str,
    category: str | None = None,
    severity: str = "info",
    reference_type: str | None = None,
    reference_id: int | None = None,
) -> Notification | None:
    """Create a notification idempotently per (owner_id, dedupe_key)."""
    existing = db.scalar(
        select(Notification).where(
            Notification.owner_id == owner_id,
            Notification.dedupe_key == dedupe_key,
        )
    )
    if existing is not None:
        return None
    notif = Notification(
        owner_id=owner_id,
        type=notif_type,
        title=title[:200],
        message=message[:450],
        category=category,
        severity=severity,
        reference_type=reference_type,
        reference_id=reference_id,
        dedupe_key=dedupe_key[:180],
        is_read=False,
    )
    db.add(notif)
    return notif


def list_notifications(
    db: Session,
    owner_id: int,
    unread_only: bool = False,
    limit: int = 100,
) -> tuple[list[Notification], int, int]:
    cond = [Notification.owner_id == owner_id]
    if unread_only:
        cond.append(Notification.is_read.is_(False))
    total = int(
        db.scalar(select(func.count(Notification.id)).where(Notification.owner_id == owner_id)) or 0
    )
    unread = int(
        db.scalar(
            select(func.count(Notification.id)).where(
                Notification.owner_id == owner_id,
                Notification.is_read.is_(False),
            )
        )
        or 0
    )
    items = list(
        db.scalars(
            select(Notification)
            .where(*cond)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .limit(limit)
        ).all()
    )
    return items, total, unread


def mark_notification_read(db: Session, owner_id: int, notification_id: int) -> Notification | None:
    notif = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.owner_id == owner_id,
        )
    )
    if notif is None:
        return None
    notif.is_read = True
    db.add(notif)
    db.commit()
    db.refresh(notif)
    return notif


def mark_all_notifications_read(db: Session, owner_id: int) -> int:
    res = db.execute(
        update(Notification)
        .where(Notification.owner_id == owner_id, Notification.is_read.is_(False))
        .values(is_read=True)
    )
    db.commit()
    return int(res.rowcount or 0)
