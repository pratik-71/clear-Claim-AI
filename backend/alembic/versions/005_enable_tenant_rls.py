"""Enable Postgres Row-Level Security (RLS) across tenant-scoped tables.

Revision ID: 005_enable_tenant_rls
Revises: 004_create_pii_token_vault
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "005_enable_tenant_rls"
down_revision: str | None = "004_create_pii_token_vault"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES_NEEDING_TENANT_COLUMN = (
    "policy_parents",
    "policy_chunks",
    "payout_disbursements",
    "payout_audit_logs",
    "pii_token_vault",
)

_ALL_RLS_TABLES = (
    "policy_parents",
    "policy_chunks",
    "claim_history",
    "deductible_remaining",
    "payout_disbursements",
    "payout_audit_logs",
    "pii_token_vault",
)


def upgrade() -> None:
    for table_name in _TABLES_NEEDING_TENANT_COLUMN:
        op.add_column(
            table_name,
            sa.Column(
                "tenant_id",
                sa.String(length=64),
                server_default="default",
                nullable=False,
            ),
        )
        op.create_index(f"ix_{table_name}_tenant_id", table_name, ["tenant_id"])

    for table_name in _ALL_RLS_TABLES:
        op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY tenant_isolation_{table_name}
            ON {table_name}
            USING (tenant_id = current_setting('app.current_tenant', true))
            WITH CHECK (tenant_id = current_setting('app.current_tenant', true))
            """
        )


def downgrade() -> None:
    for table_name in _ALL_RLS_TABLES:
        op.execute(
            f"DROP POLICY IF EXISTS tenant_isolation_{table_name} ON {table_name}"
        )
        op.execute(f"ALTER TABLE {table_name} DISABLE ROW LEVEL SECURITY")

    for table_name in _TABLES_NEEDING_TENANT_COLUMN:
        op.drop_index(f"ix_{table_name}_tenant_id", table_name=table_name)
        op.drop_column(table_name, "tenant_id")
