from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.schemas.phase6 import NotificationListResponse, NotificationResponse
from app.services import budget_service, notification_service, recurring_service

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=NotificationListResponse)
def list_notifications(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    unread_only: bool = Query(default=False),
    refresh: bool = Query(default=True),
):
    if refresh:
        # Refresh budget threshold alerts & upcoming recurring reminders idempotently
        budget_service.get_budgets_summary(
            db, current_user.id, tz_name=current_user.preferred_timezone, active_only=True
        )
        recurring_service.sync_recurring_reminders(
            db, current_user.id, tz_name=current_user.preferred_timezone
        )

    items, total, unread = notification_service.list_notifications(
        db, current_user.id, unread_only=unread_only
    )
    return NotificationListResponse(
        items=[NotificationResponse.model_validate(n) for n in items],
        total=total,
        unread_count=unread,
    )


@router.patch("/{notification_id}/read", response_model=NotificationResponse)
def mark_read(
    notification_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    notif = notification_service.mark_notification_read(db, current_user.id, notification_id)
    if notif is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found.",
        )
    return NotificationResponse.model_validate(notif)


@router.post("/read-all")
def mark_all_read(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    updated = notification_service.mark_all_notifications_read(db, current_user.id)
    return {"status": "ok", "updated_count": updated}
