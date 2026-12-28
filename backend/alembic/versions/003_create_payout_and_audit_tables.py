"""Create payout_disbursements and append-only payout_audit_logs tables.

Revision ID: 003_create_payout_and_audit_tables
Revises: 002_create_readonly_sql_tables
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "003_create_payout_and_audit_tables"
down_revision: str | None = "002_create_readonly_sql_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "payout_disbursements",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("claim_id", sa.String(length=64), nullable=False),
        sa.Column("member_id", sa.String(length=64), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("adjuster_id", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("claim_id"),
        sa.UniqueConstraint("idempotency_key"),
    )
    op.create_index(
        "ix_payout_disbursements_member_id", "payout_disbursements", ["member_id"]
    )

    op.create_table(
        "payout_audit_logs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("claim_id", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("adjuster_id", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_payout_audit_logs_claim_id", "payout_audit_logs", ["claim_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_payout_audit_logs_claim_id", table_name="payout_audit_logs")
    op.drop_table("payout_audit_logs")
    op.drop_index(
        "ix_payout_disbursements_member_id", table_name="payout_disbursements"
    )
    op.drop_table("payout_disbursements")
