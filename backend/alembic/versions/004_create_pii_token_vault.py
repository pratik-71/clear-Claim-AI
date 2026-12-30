"""Create pii_token_vault table for Presidio placeholder mappings.

Revision ID: 004_create_pii_token_vault
Revises: 003_create_payout_and_audit_tables
Create Date: 2026-12-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "004_create_pii_token_vault"
down_revision: str | None = "003_create_payout_and_audit_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pii_token_vault",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("vault_id", sa.String(length=64), nullable=False),
        sa.Column("placeholder", sa.String(length=64), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("original_value", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_pii_token_vault_vault_id", "pii_token_vault", ["vault_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_pii_token_vault_vault_id", table_name="pii_token_vault")
    op.drop_table("pii_token_vault")
