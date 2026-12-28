"""Create claim_history, deductible_remaining, and locked-down mcp_readonly Postgres role.

Revision ID: 002_create_readonly_sql_tables
Revises: 001_create_policy_tables
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "002_create_readonly_sql_tables"
down_revision: str | None = "001_create_policy_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "claim_history",
        sa.Column("claim_id", sa.String(length=64), nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("member_id", sa.String(length=64), nullable=False),
        sa.Column("policy_id", sa.String(length=64), nullable=False),
        sa.Column("cpt_code", sa.String(length=16), nullable=False),
        sa.Column("service_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("insurance_pay", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.PrimaryKeyConstraint("claim_id"),
    )
    op.create_index("ix_claim_history_tenant_id", "claim_history", ["tenant_id"])
    op.create_index("ix_claim_history_member_id", "claim_history", ["member_id"])

    op.create_table(
        "deductible_remaining",
        sa.Column("member_id", sa.String(length=64), nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("policy_id", sa.String(length=64), nullable=False),
        sa.Column(
            "remaining_starting_policy_share",
            sa.Numeric(precision=12, scale=2),
            nullable=False,
        ),
        sa.Column("visit_fee", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column(
            "remaining_policy_limit",
            sa.Numeric(precision=12, scale=2),
            nullable=True,
        ),
        sa.PrimaryKeyConstraint("member_id"),
    )
    op.create_index(
        "ix_deductible_remaining_tenant_id", "deductible_remaining", ["tenant_id"]
    )

    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mcp_readonly') THEN
                CREATE ROLE mcp_readonly WITH LOGIN PASSWORD 'readonly_secret';
            END IF;
        END
        $$;
        """
    )
    op.execute("GRANT USAGE ON SCHEMA public TO mcp_readonly")
    op.execute("GRANT SELECT ON claim_history, deductible_remaining TO mcp_readonly")
    op.execute("ALTER ROLE mcp_readonly SET statement_timeout = '3000ms'")


def downgrade() -> None:
    op.execute("REVOKE ALL ON claim_history, deductible_remaining FROM mcp_readonly")
    op.drop_index("ix_deductible_remaining_tenant_id", table_name="deductible_remaining")
    op.drop_table("deductible_remaining")
    op.drop_index("ix_claim_history_member_id", table_name="claim_history")
    op.drop_index("ix_claim_history_tenant_id", table_name="claim_history")
    op.drop_table("claim_history")
