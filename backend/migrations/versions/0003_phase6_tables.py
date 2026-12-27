"""Phase 6 tables: budgets, budget_alerts, recurring_expenses, notifications

Revision ID: 0003_phase6_tables
Revises: 0002_phase4_categorization
Create Date: 2026-12-27 16:08:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_phase6_tables"
down_revision: Union[str, Sequence[str], None] = "0002_phase4_categorization"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "budgets",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("scope", sa.String(length=24), nullable=False),
        sa.Column("category", sa.String(length=80), nullable=True),
        sa.Column("subcategory", sa.String(length=80), nullable=True),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("period_type", sa.String(length=20), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("is_recurring", sa.Boolean(), nullable=False),
        sa.Column("alert_thresholds", sa.String(length=64), nullable=False),
        sa.Column("description", sa.String(length=300), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("amount > 0", name="ck_budgets_amount_positive"),
        sa.CheckConstraint(
            "scope IN ('overall', 'category', 'subcategory')",
            name="ck_budgets_scope_valid",
        ),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_budgets_id", "budgets", ["id"], unique=False)
    op.create_index("ix_budgets_owner_id", "budgets", ["owner_id"], unique=False)
    op.create_index("ix_budgets_category", "budgets", ["category"], unique=False)
    op.create_index("ix_budgets_start_date", "budgets", ["start_date"], unique=False)
    op.create_index("ix_budgets_end_date", "budgets", ["end_date"], unique=False)
    op.create_index("ix_budgets_is_active", "budgets", ["is_active"], unique=False)
    op.create_index(
        "ix_budgets_owner_active_period",
        "budgets",
        ["owner_id", "is_active", "start_date", "end_date"],
        unique=False,
    )

    op.create_table(
        "budget_alerts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("budget_id", sa.Integer(), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("threshold_percent", sa.Integer(), nullable=False),
        sa.Column("amount_spent", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("budget_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("percent_consumed", sa.Float(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("message", sa.String(length=400), nullable=False),
        sa.Column("category", sa.String(length=80), nullable=True),
        sa.Column("is_read", sa.Boolean(), nullable=False),
        sa.Column("triggered_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["budget_id"], ["budgets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "budget_id",
            "period_start",
            "period_end",
            "threshold_percent",
            name="uq_budget_alerts_unique_threshold",
        ),
    )
    op.create_index("ix_budget_alerts_id", "budget_alerts", ["id"], unique=False)
    op.create_index("ix_budget_alerts_owner_id", "budget_alerts", ["owner_id"], unique=False)
    op.create_index("ix_budget_alerts_budget_id", "budget_alerts", ["budget_id"], unique=False)
    op.create_index("ix_budget_alerts_is_read", "budget_alerts", ["is_read"], unique=False)

    op.create_table(
        "recurring_expenses",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("merchant", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=80), nullable=False),
        sa.Column("subcategory", sa.String(length=80), nullable=True),
        sa.Column("typical_amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("frequency", sa.String(length=20), nullable=False),
        sa.Column("last_payment_date", sa.Date(), nullable=False),
        sa.Column("next_expected_date", sa.Date(), nullable=False),
        sa.Column("observed_count", sa.Integer(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("notes", sa.String(length=300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("typical_amount > 0", name="ck_recurring_amount_positive"),
        sa.CheckConstraint(
            "frequency IN ('weekly', 'monthly', 'quarterly', 'annual')",
            name="ck_recurring_frequency_valid",
        ),
        sa.CheckConstraint(
            "status IN ('detected', 'confirmed', 'paused', 'rejected')",
            name="ck_recurring_status_valid",
        ),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "owner_id",
            "merchant",
            "frequency",
            name="uq_recurring_owner_merchant_freq",
        ),
    )
    op.create_index("ix_recurring_expenses_id", "recurring_expenses", ["id"], unique=False)
    op.create_index(
        "ix_recurring_expenses_owner_id", "recurring_expenses", ["owner_id"], unique=False
    )
    op.create_index(
        "ix_recurring_expenses_merchant", "recurring_expenses", ["merchant"], unique=False
    )
    op.create_index(
        "ix_recurring_expenses_category", "recurring_expenses", ["category"], unique=False
    )
    op.create_index(
        "ix_recurring_expenses_next_expected_date",
        "recurring_expenses",
        ["next_expected_date"],
        unique=False,
    )
    op.create_index(
        "ix_recurring_expenses_status", "recurring_expenses", ["status"], unique=False
    )

    op.create_table(
        "notifications",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(length=32), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("message", sa.String(length=450), nullable=False),
        sa.Column("category", sa.String(length=80), nullable=True),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("reference_type", sa.String(length=32), nullable=True),
        sa.Column("reference_id", sa.Integer(), nullable=True),
        sa.Column("dedupe_key", sa.String(length=180), nullable=False),
        sa.Column("is_read", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "dedupe_key", name="uq_notifications_owner_dedupe"),
    )
    op.create_index("ix_notifications_id", "notifications", ["id"], unique=False)
    op.create_index("ix_notifications_owner_id", "notifications", ["owner_id"], unique=False)
    op.create_index("ix_notifications_type", "notifications", ["type"], unique=False)
    op.create_index("ix_notifications_is_read", "notifications", ["is_read"], unique=False)
    op.create_index(
        "ix_notifications_owner_read_created",
        "notifications",
        ["owner_id", "is_read", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_table("notifications")
    op.drop_table("recurring_expenses")
    op.drop_table("budget_alerts")
    op.drop_table("budgets")
