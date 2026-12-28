"""
What this file does: Tests the LangGraph claim workflow, code-controlled branching, and retry caps (`11.1` & `11.2`).
Where data comes from: Sample claim text, stubbed retriever, stubbed extractor, and member history.
What we do: Verifies HITL branching (>$2,500 vs routine <=$2,500), retry recovery, and max-3 retry cap.
What we pass next: Reports pass/fail results via `pytest` offline.
"""

from datetime import date
from decimal import Decimal

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from app.agents.claim_graph import (
    build_claim_graph,
    build_claim_thread_config,
)
from app.schemas.llm_schemas.claim_extract_schema import (
    ClaimLineItem,
    ExtractedClaimPacket,
    PatientMetadata,
)
from app.schemas.llm_schemas.policy_extract_schema import PolicyDataExtract
from app.services.llm.extract_details_from_claim import ClaimExtractionFailedError
from app.services.retrieval.reranker import RetrievedPolicyContext


class _FakeExtractor:
    def __init__(
        self,
        packet: ExtractedClaimPacket | None = None,
        fail_times: int = 0,
    ) -> None:
        self._packet = packet
        self._fail_times = fail_times
        self.calls = 0

    async def extract_claim_from_text(
        self,
        raw_user_bill_text: str,
        *,
        is_appeal: bool = False,
        has_complex_dispute: bool = False,
    ) -> ExtractedClaimPacket:
        self.calls += 1
        if self.calls <= self._fail_times:
            raise ClaimExtractionFailedError("Temporary invalid JSON from LLM.")
        assert self._packet is not None
        return self._packet


def _sample_packet(billed: Decimal) -> ExtractedClaimPacket:
    return ExtractedClaimPacket(
        claim_id="CLM-LG-101",
        provider_name="City General Hospital",
        patient=PatientMetadata(
            member_id="MEM-101",
            policy_id="POL-2026",
            policy_effective_date=date(2026, 1, 1),
            policy_expiration_date=date(2026, 12, 31),
        ),
        line_items=[
            ClaimLineItem(
                cpt_code="73721",
                description="Knee MRI",
                service_date=date(2026, 6, 15),
                units=1,
                billed_amount=billed,
            )
        ],
    )


@pytest.mark.anyio
async def test_claim_graph_routes_high_payout_to_hitl_gate_and_attaches_citations() -> None:
    sample_citation = PolicyDataExtract(
        policy_id="POL-2026",
        page_number=14,
        section_title="Imaging & Prior Auth",
        rule_text="CPT 73721 Knee MRI requires prior auth.",
    )
    sample_context = RetrievedPolicyContext(
        parent_id="POL-2026::p14",
        policy_id="POL-2026",
        section_title="Imaging & Prior Auth",
        page_start=14,
        page_end=14,
        effective_date=date(2026, 1, 1),
        content_markdown="CPT 73721 Knee MRI requires prior auth.",
        rerank_score=0.98,
        matched_child_ids=("POL-2026::p14::c1",),
        citation=sample_citation,
    )

    async def fake_retriever(query: str, policy_id: str) -> list[RetrievedPolicyContext]:
        return [sample_context]

    async def fake_history(member_id: str) -> dict[str, Decimal | None]:
        return {
            "remaining_starting_policy_share": Decimal("100.00"),
            "visit_fee": Decimal("25.00"),
            "remaining_policy_limit": None,
        }

    compiled_graph = build_claim_graph(
        extractor=_FakeExtractor(_sample_packet(Decimal("2800.00"))),  # type: ignore[arg-type]
        clause_retriever=fake_retriever,
        history_lookup=fake_history,
    )

    final_state = await compiled_graph.ainvoke(
        {
            "raw_user_bill_text": "Member MEM-101, CPT 73721 Knee MRI billed $2800.00.",
            "policy_id": "POL-2026",
            "is_appeal": False,
        }
    )

    assert final_state["steps_completed"] == [
        "retrieve_clauses",
        "extract_items",
        "query_history",
        "compute_payout",
        "hitl_gate",
        "finalize",
    ]
    assert final_state["selected_model"] == "gpt-4o-mini"
    assert final_state["requires_human_approval"] is True
    assert final_state["payout_result"].insurance_pay == Decimal("2675.00")
    assert final_state["payout_result"].matched_policy_rules[0].page_number == 14


@pytest.mark.anyio
async def test_routine_claim_skips_hitl_gate_and_retries_once_on_transient_failure() -> None:
    extractor = _FakeExtractor(_sample_packet(Decimal("240.00")), fail_times=1)
    compiled_graph = build_claim_graph(
        extractor=extractor,  # type: ignore[arg-type]
    )

    final_state = await compiled_graph.ainvoke(
        {
            "raw_user_bill_text": "Member MEM-101, CPT 73721 billed $240.00.",
            "policy_id": "POL-2026",
        }
    )

    assert extractor.calls == 2
    assert final_state["retry_count"] == 1
    assert final_state["requires_human_approval"] is False
    # Routine <= $2,500 claim skips hitl_gate and goes straight to finalize
    assert final_state["steps_completed"] == [
        "retrieve_clauses",
        "extract_items",
        "extract_items",
        "query_history",
        "compute_payout",
        "finalize",
    ]
    assert final_state["payout_result"].status == "approved"


@pytest.mark.anyio
async def test_extraction_stops_cleanly_after_max_3_retries() -> None:
    extractor = _FakeExtractor(packet=None, fail_times=10)
    compiled_graph = build_claim_graph(
        extractor=extractor,  # type: ignore[arg-type]
        default_max_retries=3,
    )

    final_state = await compiled_graph.ainvoke(
        {
            "raw_user_bill_text": "Appeal reconsideration for CPT 73721.",
            "is_appeal": True,
        }
    )

    assert extractor.calls == 3
    assert final_state["retry_count"] == 3
    assert final_state["model_tier"] == "smart_reasoning"
    assert final_state["selected_model"] == "gpt-4o"
    assert "Temporary invalid JSON" in final_state["error"]
    assert final_state["steps_completed"][-1] == "finalize"


@pytest.mark.anyio
async def test_claim_graph_saves_checkpoint_snapshot_by_claim_thread_id() -> None:
    checkpointer = InMemorySaver()
    compiled_graph = build_claim_graph(
        extractor=_FakeExtractor(_sample_packet(Decimal("240.00"))),  # type: ignore[arg-type]
        checkpointer=checkpointer,
    )
    thread_config = build_claim_thread_config("CLM-LG-101")

    await compiled_graph.ainvoke(
        {
            "raw_user_bill_text": "Member MEM-101, CPT 73721 billed $240.00.",
            "policy_id": "POL-2026",
        },
        config=thread_config,
    )

    saved_snapshot = await compiled_graph.aget_state(thread_config)
    assert saved_snapshot.values["payout_result"].claim_id == "CLM-LG-101"
    assert saved_snapshot.values["steps_completed"][-1] == "finalize"


@pytest.mark.anyio
async def test_claim_graph_pauses_at_hitl_gate_with_interrupt_and_resumes() -> None:
    checkpointer = InMemorySaver()
    compiled_graph = build_claim_graph(
        extractor=_FakeExtractor(_sample_packet(Decimal("2800.00"))),  # type: ignore[arg-type]
        checkpointer=checkpointer,
    )
    thread_config = build_claim_thread_config("CLM-HITL-PAUSE-1")

    paused_state = await compiled_graph.ainvoke(
        {
            "raw_user_bill_text": "Member MEM-101, CPT 73721 Knee MRI billed $2800.00.",
            "policy_id": "POL-2026",
        },
        config=thread_config,
    )

    assert "__interrupt__" in paused_state
    assert paused_state["payout_result"].status == "needs_human_review"

    snapshot = await compiled_graph.aget_state(thread_config)
    assert snapshot.next == ("hitl_gate",)

    resumed_state = await compiled_graph.ainvoke(
        Command(resume={"decision": "approved", "auditor_id": "auditor_jane"}),
        config=thread_config,
    )

    assert resumed_state["human_decision"] == "approved"
    assert resumed_state["auditor_id"] == "auditor_jane"
    assert resumed_state["requires_human_approval"] is False
    assert resumed_state["payout_result"].status == "approved"
    assert resumed_state["steps_completed"][-1] == "finalize"
    assert any(
        "auditor_jane" in check for check in resumed_state["payout_result"].checks_done
    )
