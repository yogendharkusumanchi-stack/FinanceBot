from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TrainingFeedback(Base):
    """Stores user-corrected transaction categorizations for future ML retraining."""

    __tablename__ = "training_feedback"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    owner_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    transaction_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    raw_description: Mapped[str] = mapped_column(String(500), nullable=False)
    normalized_text: Mapped[str] = mapped_column(String(500), nullable=False)
    transaction_type: Mapped[str] = mapped_column(String(16), nullable=False)
    previous_category: Mapped[str] = mapped_column(String(80), nullable=False)
    corrected_category: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    included_in_model: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    owner = relationship("User", back_populates="feedback_entries")
    transaction = relationship("Transaction", back_populates="feedback_entries")


class MerchantRule(Base):
    """Editable merchant keyword -> category rules (global defaults + user overrides)."""

    __tablename__ = "merchant_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    owner_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    keyword: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    subcategory: Mapped[str | None] = mapped_column(String(80), nullable=True)
    transaction_type: Mapped[str] = mapped_column(String(16), nullable=False, default="expense")
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=200)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, nullable=False
    )

    owner = relationship("User", back_populates="merchant_rules")

    __table_args__ = (
        UniqueConstraint("owner_id", "keyword", name="uq_merchant_rules_owner_keyword"),
    )
