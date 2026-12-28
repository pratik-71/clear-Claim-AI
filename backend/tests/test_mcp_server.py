"""
What this file does: Tests the standalone MCP servers and Read vs. Write tool isolation (`12.1` & `12.2`).
Where data comes from: `mcp_server/read_tools.py`, `mcp_server/write_tools.py`, and `mcp_server/server.py`.
What we do: Verifies read server excludes `disburse_claim`, write server enforces HITL approval & idempotency, and inputs validate.
What we pass next: Reports pass/fail results via `pytest` offline.
"""

import json
from decimal import Decimal

import pytest

from mcp_server.server import (
    create_clearclaim_mcp_server,
    create_write_mcp_server,
)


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
async def test_write_mcp_server_enforces_hitl_approval_and_pay_once_idempotency() -> None:
    ledger: dict[str, Decimal] = {}
    write_server = create_write_mcp_server(disbursed_ledger=ledger)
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
                }
            },
        )

    # Approved payout succeeds once
    first_call = await write_server.call_tool(
        "disburse_claim",
        {
            "request": {
                "claim_id": "CLM-HIGH-1",
                "member_id": "MEM-101",
                "amount": "2800.00",
                "approved_by": "auditor_jane",
            }
        },
    )
    first_payload = json.loads(first_call.content[0].text)
    assert first_payload["status"] == "disbursed"
    assert first_payload["already_disbursed"] is False

    # Re-calling with same claim_id returns already_disbursed without double-paying
    second_call = await write_server.call_tool(
        "disburse_claim",
        {
            "request": {
                "claim_id": "CLM-HIGH-1",
                "member_id": "MEM-101",
                "amount": "2800.00",
                "approved_by": "auditor_jane",
            }
        },
    )
    second_payload = json.loads(second_call.content[0].text)
    assert second_payload["status"] == "already_disbursed"
    assert second_payload["already_disbursed"] is True


@pytest.mark.anyio
async def test_mcp_server_rejects_invalid_pydantic_input() -> None:
    server = create_clearclaim_mcp_server()

    with pytest.raises(Exception):
        await server.call_tool(
            "get_deductible_remaining",
            {"request": {"member_id": "   ", "policy_id": "POL-2026"}},
        )
