"""
What this file does: Sets `app.current_tenant` in Postgres transactions so Row-Level Security (RLS) isolates tenants (`18.2`).
Where data comes from: `AuthenticatedUser.tenant_id` from `app/core/auth.py`.
What we do: Executes `SET LOCAL app.current_tenant` inside the active async DB transaction.
What we pass next: Postgres RLS policies automatically restrict all reads/writes to that tenant.
"""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def apply_tenant_rls(session: AsyncSession, tenant_id: str) -> None:
    """Bind the current Postgres transaction to `tenant_id` for RLS enforcement."""
    cleaned_tenant = tenant_id.strip()
    if not cleaned_tenant:
        raise ValueError("tenant_id cannot be empty when applying RLS.")
    await session.execute(
        text("SELECT set_config('app.current_tenant', :tenant_id, true)"),
        {"tenant_id": cleaned_tenant},
    )
