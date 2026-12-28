"""
What this file does: Tests the standalone MCP servers, Read vs. Write isolation, idempotency_key, and audit logs (`12.1`, `12.2`, `14.2`).
Where data comes from: `mcp_server/read_tools.py`, `mcp_server/write_tools.py`, and Alembic `003`.
What we do: Verifies read/write separation, HITL approval, pay-once idempotency_key, append-only audit log, and migration DDL.
What we pass next: Reports pass/fail results via `pytest` offline.
"""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from pytest import CaptureFixture

from mcp_server.server import (
    create_clearclaim_mcp_server,
    create_write_mcp_server,
)
from mcp_server.write_tools import AuditLogEntry


@pytest.mark.anyio
async def test_read_mcp_server_lists_only_read_tools_and_excludes_disburse() -> None:
    server = create_clearclaim_mcp_server()
    tools = await server.list_tools()
    tool_names = {tool.name for tool in tools}

    assert {
        "get_deductible_remaining",
        "query_claim_history",
        "calculate_payout_preview",
    }.issubset(tool_names)
    assert "disburse_claim" not in tool_names

    deductible_result = await server.call_tool(
        "get_deductible_remaining",
        {"request": {"member_id": "MEM-101", "policy_id": "POL-2026"}},
    )
    payload = json.loads(deductible_result.content[0].text)
    assert payload["member_id"] == "MEM-101"
    assert payload["remaining_starting_policy_share"] == "100.00"
    assert payload["visit_fee"] == "25.00"

    payout_result = await server.call_tool(
        "calculate_payout_preview",
        {
            "request": {
                "total_billed": "2800.00",
                "remaining_starting_policy_share": "100.00",
                "visit_fee": "25.00",
            }
        },
    )
    payout_payload = json.loads(payout_result.content[0].text)
    assert payout_payload["insurance_pay"] == "2675.00"
    assert payout_payload["needs_human_review"] is True


@pytest.mark.anyio
async def test_write_mcp_server_enforces_hitl_approval_idempotency_key_and_audit_log() -> None:
    ledger: dict[str, Decimal] = {}
    audit_log: list[AuditLogEntry] = []
    write_server = create_write_mcp_server(
        disbursed_ledger=ledger,
        audit_log=audit_log,
    )
    write_tool_names = {tool.name for tool in await write_server.list_tools()}
    assert write_tool_names == {"disburse_claim"}

    # High payout without Senior Auditor approval must be blocked
    with pytest.raises(Exception):
        await write_server.call_tool(
            "disburse_claim",
            {
                "request": {
                    "claim_id": "CLM-HIGH-1",
                    "member_id": "MEM-101",
                    "amount": "2800.00",
                    "adjuster_id": "auditor_jane",
                    "idempotency_key": "idem-high-1",
                }
            },
        )

    # Approved payout succeeds once and writes 1 append-only audit entry
    first_call = await write_server.call_tool(
        "disburse_claim",
        {
            "request": {
                "claim_id": "CLM-HIGH-1",
                "member_id": "MEM-101",
                "amount": "2800.00",
                "adjuster_id": "auditor_jane",
                "idempotency_key": "idem-high-1",
                "approved_by": "auditor_jane",
            }
        },
    )
    first_payload = json.loads(first_call.content[0].text)
    assert first_payload["status"] == "disbursed"
    assert first_payload["already_disbursed"] is False
    assert first_payload["idempotency_key"] == "idem-high-1"
    assert len(audit_log) == 1

    # Re-calling with same idempotency_key returns already_disbursed without double-paying or extra audit log
    second_call = await write_server.call_tool(
        "disburse_claim",
        {
            "request": {
                "claim_id": "CLM-HIGH-1",
                "member_id": "MEM-101",
                "amount": "2800.00",
                "adjuster_id": "auditor_jane",
                "idempotency_key": "idem-high-1",
                "approved_by": "auditor_jane",
            }
        },
    )
    second_payload = json.loads(second_call.content[0].text)
    assert second_payload["status"] == "already_disbursed"
    assert second_payload["already_disbursed"] is True
    assert len(audit_log) == 1


@pytest.mark.anyio
async def test_mcp_server_rejects_invalid_pydantic_input() -> None:
    server = create_clearclaim_mcp_server()

    with pytest.raises(Exception):
        await server.call_tool(
            "get_deductible_remaining",
            {"request": {"member_id": "   ", "policy_id": "POL-2026"}},
        )


def test_alembic_003_migration_creates_payout_and_audit_tables(
    capsys: CaptureFixture[str],
) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))

    command.upgrade(alembic_cfg, "head", sql=True)
    generated_sql = capsys.readouterr().out

    assert "CREATE TABLE payout_disbursements" in generated_sql
    assert "UNIQUE (idempotency_key)" in generated_sql
    assert "CREATE TABLE payout_audit_logs" in generated_sql
