"""Phase 4 categorization fields: subcategory, review_status, evidence, timestamp, rule priority

Revision ID: 0002_phase4_categorization
Revises: 0001_initial_schema
Create Date: 2026-12-27 15:40:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_phase4_categorization"
down_revision: Union[str, Sequence[str], None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add additive columns to transactions (preserves all existing records)
    with op.batch_alter_table("transactions") as batch_op:
        batch_op.add_column(sa.Column("subcategory", sa.String(length=80), nullable=True))
        batch_op.add_column(
            sa.Column(
                "review_status",
                sa.String(length=24),
                nullable=False,
                server_default="auto_approved",
            )
        )
        batch_op.add_column(
            sa.Column("classification_evidence", sa.String(length=300), nullable=True)
        )
        batch_op.add_column(
            sa.Column("classified_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.create_index("ix_transactions_subcategory", ["subcategory"], unique=False)
        batch_op.create_index("ix_transactions_review_status", ["review_status"], unique=False)

    # Add additive columns to merchant_rules (preserves all 129 existing rules)
    with op.batch_alter_table("merchant_rules") as batch_op:
        batch_op.add_column(sa.Column("subcategory", sa.String(length=80), nullable=True))
        batch_op.add_column(
            sa.Column("priority", sa.Integer(), nullable=False, server_default="200")
        )

    # Backfill review_status safely for existing rows
    op.execute(
        "UPDATE transactions SET review_status = 'manually_corrected' WHERE is_corrected = 1"
    )
    op.execute(
        "UPDATE transactions SET review_status = 'needs_review' "
        "WHERE is_corrected = 0 AND category = 'Needs Review'"
    )
    op.execute(
        "UPDATE transactions SET review_status = 'auto_approved' "
        "WHERE is_corrected = 0 AND category != 'Needs Review'"
    )


def downgrade() -> None:
    with op.batch_alter_table("merchant_rules") as batch_op:
        batch_op.drop_column("priority")
        batch_op.drop_column("subcategory")

    with op.batch_alter_table("transactions") as batch_op:
        batch_op.drop_index("ix_transactions_review_status")
        batch_op.drop_index("ix_transactions_subcategory")
        batch_op.drop_column("classified_at")
        batch_op.drop_column("classification_evidence")
        batch_op.drop_column("review_status")
        batch_op.drop_column("subcategory")
