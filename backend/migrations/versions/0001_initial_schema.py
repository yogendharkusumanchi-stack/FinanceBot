"""Initial schema: users, transactions, training_feedback, merchant_rules

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-23 22:45:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=True),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("preferred_currency", sa.String(length=10), nullable=False),
        sa.Column("preferred_timezone", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_users_id"), "users", ["id"], unique=False)
    op.create_index(op.f("ix_users_email"), "users", ["email"], unique=True)

    op.create_table(
        "transactions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("transaction_date", sa.Date(), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("merchant", sa.String(length=200), nullable=True),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("transaction_type", sa.String(length=16), nullable=False),
        sa.Column("category", sa.String(length=80), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("categorization_source", sa.String(length=32), nullable=False),
        sa.Column("is_corrected", sa.Boolean(), nullable=False),
        sa.Column("import_hash", sa.String(length=64), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("amount > 0", name="ck_transactions_amount_positive"),
        sa.CheckConstraint(
            "transaction_type IN ('income', 'expense')",
            name="ck_transactions_type_valid",
        ),
        sa.CheckConstraint(
            "confidence >= 0 AND confidence <= 1",
            name="ck_transactions_confidence_range",
        ),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "import_hash", name="uq_transactions_owner_import_hash"),
    )
    op.create_index(op.f("ix_transactions_id"), "transactions", ["id"], unique=False)
    op.create_index(op.f("ix_transactions_owner_id"), "transactions", ["owner_id"], unique=False)
    op.create_index(
        op.f("ix_transactions_transaction_date"),
        "transactions",
        ["transaction_date"],
        unique=False,
    )
    op.create_index(op.f("ix_transactions_merchant"), "transactions", ["merchant"], unique=False)
    op.create_index(
        op.f("ix_transactions_transaction_type"),
        "transactions",
        ["transaction_type"],
        unique=False,
    )
    op.create_index(op.f("ix_transactions_category"), "transactions", ["category"], unique=False)
    op.create_index(
        op.f("ix_transactions_import_hash"), "transactions", ["import_hash"], unique=False
    )
    op.create_index(
        "ix_transactions_owner_date",
        "transactions",
        ["owner_id", "transaction_date"],
        unique=False,
    )
    op.create_index(
        "ix_transactions_owner_category",
        "transactions",
        ["owner_id", "category"],
        unique=False,
    )
    op.create_index(
        "ix_transactions_owner_type_date",
        "transactions",
        ["owner_id", "transaction_type", "transaction_date"],
        unique=False,
    )

    op.create_table(
        "training_feedback",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("transaction_id", sa.Integer(), nullable=True),
        sa.Column("raw_description", sa.String(length=500), nullable=False),
        sa.Column("normalized_text", sa.String(length=500), nullable=False),
        sa.Column("transaction_type", sa.String(length=16), nullable=False),
        sa.Column("previous_category", sa.String(length=80), nullable=False),
        sa.Column("corrected_category", sa.String(length=80), nullable=False),
        sa.Column("included_in_model", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["transaction_id"], ["transactions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_training_feedback_id"), "training_feedback", ["id"], unique=False)
    op.create_index(
        op.f("ix_training_feedback_owner_id"), "training_feedback", ["owner_id"], unique=False
    )
    op.create_index(
        op.f("ix_training_feedback_transaction_id"),
        "training_feedback",
        ["transaction_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_training_feedback_corrected_category"),
        "training_feedback",
        ["corrected_category"],
        unique=False,
    )

    op.create_table(
        "merchant_rules",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=True),
        sa.Column("keyword", sa.String(length=160), nullable=False),
        sa.Column("category", sa.String(length=80), nullable=False),
        sa.Column("transaction_type", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("owner_id", "keyword", name="uq_merchant_rules_owner_keyword"),
    )
    op.create_index(op.f("ix_merchant_rules_id"), "merchant_rules", ["id"], unique=False)
    op.create_index(
        op.f("ix_merchant_rules_owner_id"), "merchant_rules", ["owner_id"], unique=False
    )
    op.create_index(op.f("ix_merchant_rules_keyword"), "merchant_rules", ["keyword"], unique=False)


def downgrade() -> None:
    op.drop_table("merchant_rules")
    op.drop_table("training_feedback")
    op.drop_table("transactions")
    op.drop_table("users")
