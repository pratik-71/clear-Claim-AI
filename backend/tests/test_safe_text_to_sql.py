"""
What this file does: Tests Phase 13 read-only DB role DDL, sqlglot SQL validation, and max-3 auto-fix retries.
Where data comes from: `safe_text_to_sql.py` and Alembic migration `002_create_readonly_sql_tables`.
What we do: Verifies unsafe SQL is blocked, tenant_id + LIMIT are injected, and bad SQL self-heals within 3 tries.
What we pass next: Reports pass/fail results via `pytest` without requiring a live Postgres server.
"""

from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from pytest import CaptureFixture

from app.services.sql.safe_text_to_sql import (
    SafeTextToSQLRunner,
    TextToSQLFailedError,
    UnsafeSQLRejectedError,
    validate_and_rewrite_sql,
)


def test_sqlglot_blocks_destructive_multi_query_and_disallowed_tables() -> None:
    with pytest.raises(UnsafeSQLRejectedError):
        validate_and_rewrite_sql("DELETE FROM claim_history", tenant_id="tenant-a")

    with pytest.raises(UnsafeSQLRejectedError):
        validate_and_rewrite_sql(
            "SELECT * FROM claim_history; DROP TABLE claim_history;",
            tenant_id="tenant-a",
        )

    with pytest.raises(UnsafeSQLRejectedError):
        validate_and_rewrite_sql(
            "SELECT * FROM policy_chunks",
            tenant_id="tenant-a",
        )


def test_sqlglot_injects_tenant_filter_and_caps_limit() -> None:
    safe_sql = validate_and_rewrite_sql(
        "SELECT claim_id, insurance_pay FROM claim_history WHERE member_id = 'MEM-101' LIMIT 5000",
        tenant_id="tenant-acme",
        max_rows=50,
    )

    assert "tenant_id = 'tenant-acme'" in safe_sql
    assert "LIMIT 50" in safe_sql


@pytest.mark.anyio
async def test_safe_text_to_sql_auto_fixes_column_error_on_second_try() -> None:
    generated_queries: list[tuple[str | None, str]] = []

    async def fake_generator(
        question: str, tenant_id: str, error_feedback: str | None
    ) -> str:
        if error_feedback is None:
            sql = "SELECT wrong_col FROM claim_history"
        else:
            sql = "SELECT claim_id, insurance_pay FROM claim_history"
        generated_queries.append((error_feedback, sql))
        return sql

    async def fake_executor(safe_sql: str) -> list[dict[str, Any]]:
        if "wrong_col" in safe_sql:
            raise RuntimeError('column "wrong_col" does not exist')
        return [{"claim_id": "CLM-1", "insurance_pay": "180.00"}]

    runner = SafeTextToSQLRunner(
        sql_generator=fake_generator,
        sql_executor=fake_executor,
        max_retries=3,
    )
    result = await runner.run("Show recent claims", tenant_id="tenant-acme")

    assert result.attempts == 2
    assert len(result.rows) == 1
    assert 'column "wrong_col" does not exist' in (generated_queries[1][0] or "")


@pytest.mark.anyio
async def test_safe_text_to_sql_stops_after_max_3_retries() -> None:
    calls = 0

    async def always_bad_generator(
        question: str, tenant_id: str, error_feedback: str | None
    ) -> str:
        nonlocal calls
        calls += 1
        return "DROP TABLE claim_history"

    async def fake_executor(safe_sql: str) -> list[dict[str, Any]]:
        return []

    runner = SafeTextToSQLRunner(
        sql_generator=always_bad_generator,
        sql_executor=fake_executor,
        max_retries=3,
    )

    with pytest.raises(TextToSQLFailedError):
        await runner.run("Delete everything", tenant_id="tenant-acme")

    assert calls == 3


def test_alembic_002_migration_generates_mcp_readonly_role_and_timeout(
    capsys: CaptureFixture[str],
) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))

    command.upgrade(alembic_cfg, "head", sql=True)
    generated_sql = capsys.readouterr().out

    assert "CREATE ROLE mcp_readonly" in generated_sql
    assert "GRANT SELECT ON claim_history, deductible_remaining TO mcp_readonly" in generated_sql
    assert "statement_timeout = '3000ms'" in generated_sql
