"""
What this file does: Defines the LangGraph claim adjudication workflow with code-controlled branching and retry limits (`11.1` & `11.2`).
Where data comes from: Raw hospital bill text, optional policy_id, and member limit defaults.
What we do: Connects retrieval (Phase 8), extraction + model routing (Phases 2 & 4), retry caps (max 3), exact math/rules (Phase 3), and conditional HITL routing.
What we pass next: Produces a validated `ClaimPayoutResult` (or clean `error`) in `state` for the API / DecisionCard UI.
"""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Any, Literal, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from app.core.config import settings

from app.schemas.llm_response_validation_schemas.claim_result_schema import (
    ClaimPayoutResult,
)
from app.schemas.llm_schemas.claim_extract_schema import ExtractedClaimPacket
from app.schemas.llm_schemas.policy_extract_schema import PolicyDataExtract
from app.services.llm.choose_openai_model import choose_openai_model_for_claim
from app.services.llm.extract_details_from_claim import (
    ClaimBillExtractor,
    ClaimExtractionFailedError,
)
from app.services.payout_and_rules.check_hard_policy_rules import (
    evaluate_claim_with_hard_rules,
)
from app.services.retrieval.reranker import RetrievedPolicyContext
from app.services.security.guardrails import ClaimGuardrails

DEFAULT_MAX_RETRIES = 3

ClauseRetrieverFn = Callable[[str, str], Awaitable[list[RetrievedPolicyContext]]]
MemberHistoryFn = Callable[[str], Awaitable[dict[str, Decimal | None]]]


class ClaimGraphState(TypedDict, total=False):
    """Shared state folder passed from step to step through the LangGraph workflow."""

    raw_user_bill_text: str
    policy_id: str | None
    is_appeal: bool
    has_complex_dispute: bool
    remaining_starting_policy_share: Decimal
    visit_fee: Decimal
    remaining_policy_limit: Decimal | None

    selected_model: str
    model_tier: Literal["fast_small", "smart_reasoning"]
    extracted_claim: ExtractedClaimPacket
    retrieved_clauses: list[RetrievedPolicyContext]
    matched_policy_rules: list[PolicyDataExtract]
    payout_result: ClaimPayoutResult
    requires_human_approval: bool
    human_decision: Literal["approved", "denied"] | None
    auditor_id: str | None
    retry_count: int
    max_retries: int
    steps_completed: list[str]
    error: str | None


async def _default_clause_retriever(
    query_text: str, policy_id: str
) -> list[RetrievedPolicyContext]:
    """Default no-op retriever when no DB session is wired (overridden in production/tests)."""
    return []


async def _default_history_lookup(member_id: str) -> dict[str, Decimal | None]:
    """Default member history lookup returning zero overrides when no DB is attached."""
    return {}


def build_claim_thread_config(claim_id: str) -> dict[str, dict[str, str]]:
    """Build LangGraph run config using `claim_id` as the checkpoint `thread_id`."""
    cleaned_id = claim_id.strip()
    if not cleaned_id:
        raise ValueError("claim_id cannot be empty.")
    return {"configurable": {"thread_id": cleaned_id}}


@asynccontextmanager
async def open_postgres_checkpointer(
    database_url: str | None = None,
) -> AsyncIterator[Any]:
    """Open LangGraph's AsyncPostgresSaver and ensure checkpoint tables exist."""
    from langgraph.checkpoint.postgres.aio import (  # type: ignore[import-not-found]
        AsyncPostgresSaver,
    )

    raw_url = database_url or str(settings.DATABASE_URL)
    pg_conn_str = raw_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    async with AsyncPostgresSaver.from_conn_string(pg_conn_str) as checkpointer:
        await checkpointer.setup()
        yield checkpointer


def build_claim_graph(
    *,
    extractor: ClaimBillExtractor | None = None,
    clause_retriever: ClauseRetrieverFn | None = None,
    history_lookup: MemberHistoryFn | None = None,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
    guardrails: ClaimGuardrails | None = None,
    default_max_retries: int = DEFAULT_MAX_RETRIES,
) -> Any:
    """Compile the LangGraph workflow with code-controlled branching and retry caps (`11.2`)."""
    if default_max_retries < 1:
        raise ValueError("default_max_retries must be at least 1.")

    active_extractor = extractor or ClaimBillExtractor()
    active_retriever = clause_retriever or _default_clause_retriever
    active_history_lookup = history_lookup or _default_history_lookup
    active_guardrails = guardrails or ClaimGuardrails()

    async def retrieve_clauses(state: ClaimGraphState) -> dict[str, Any]:
        """Step 1: Retrieve relevant policy sections & citations (Phase 8)."""
        policy_id = state.get("policy_id") or ""
        query_text = state["raw_user_bill_text"]
        contexts = (
            await active_retriever(query_text, policy_id)
            if policy_id and query_text.strip()
            else []
        )
        citations = [ctx.citation for ctx in contexts]
        steps = [*state.get("steps_completed", []), "retrieve_clauses"]
        return {
            "retrieved_clauses": contexts,
            "matched_policy_rules": citations,
            "steps_completed": steps,
        }

    async def extract_items(state: ClaimGraphState) -> dict[str, Any]:
        """Step 2: Run input guardrail, route model (4.1), and extract CPT claim data."""
        raw_text = state["raw_user_bill_text"]
        input_check = active_guardrails.check_input(raw_text)
        steps = [*state.get("steps_completed", []), "extract_items"]
        if not input_check.allowed:
            quarantined = active_guardrails.build_quarantined_result(
                claim_id="QUARANTINED",
                reason=input_check.reason or "Suspicious input detected.",
            )
            return {
                "payout_result": quarantined,
                "requires_human_approval": True,
                "error": input_check.reason,
                "steps_completed": steps,
            }

        is_appeal = bool(state.get("is_appeal", False))
        has_complex_dispute = bool(state.get("has_complex_dispute", False))
        current_retries = int(state.get("retry_count", 0))

        model_decision = choose_openai_model_for_claim(
            raw_user_bill_text=raw_text,
            is_appeal=is_appeal,
            has_complex_dispute=has_complex_dispute,
        )

        try:
            extracted = await active_extractor.extract_claim_from_text(
                raw_text,
                is_appeal=is_appeal,
                has_complex_dispute=has_complex_dispute,
            )
            output_check = active_guardrails.check_output(extracted)
            if not output_check.allowed:
                quarantined = active_guardrails.build_quarantined_result(
                    claim_id=extracted.claim_id,
                    reason=output_check.reason or "Unsafe AI output detected.",
                )
                return {
                    "payout_result": quarantined,
                    "requires_human_approval": True,
                    "error": output_check.reason,
                    "steps_completed": steps,
                }
            return {
                "selected_model": model_decision.model_name,
                "model_tier": model_decision.tier,
                "extracted_claim": extracted,
                "error": None,
                "steps_completed": steps,
            }
        except ClaimExtractionFailedError as exc:
            return {
                "selected_model": model_decision.model_name,
                "model_tier": model_decision.tier,
                "retry_count": current_retries + 1,
                "error": str(exc),
                "steps_completed": steps,
            }

    def route_after_extract(
        state: ClaimGraphState,
    ) -> Literal["query_history", "extract_items", "finalize"]:
        """Code-controlled branch: quarantine stops immediately, success proceeds, errors retry max 3."""
        if "payout_result" in state and state["payout_result"].status == "blocked_suspicious":
            return "finalize"
        if "extracted_claim" in state and state.get("error") is None:
            return "query_history"
        max_retries = int(state.get("max_retries", default_max_retries))
        if int(state.get("retry_count", 0)) < max_retries:
            return "extract_items"
        return "finalize"

    async def query_history(state: ClaimGraphState) -> dict[str, Any]:
        """Step 3: Load member's remaining policy share, visit fee, and annual cap."""
        extracted = state["extracted_claim"]
        history = await active_history_lookup(extracted.patient.member_id)

        remaining_share = history.get(
            "remaining_starting_policy_share",
            state.get("remaining_starting_policy_share", Decimal("0.00")),
        )
        visit_fee = history.get(
            "visit_fee",
            state.get("visit_fee", Decimal("0.00")),
        )
        remaining_limit = history.get(
            "remaining_policy_limit",
            state.get("remaining_policy_limit"),
        )
        steps = [*state.get("steps_completed", []), "query_history"]
        return {
            "remaining_starting_policy_share": remaining_share
            if remaining_share is not None
            else Decimal("0.00"),
            "visit_fee": visit_fee if visit_fee is not None else Decimal("0.00"),
            "remaining_policy_limit": remaining_limit,
            "steps_completed": steps,
        }

    async def compute_payout(state: ClaimGraphState) -> dict[str, Any]:
        """Step 4: Run exact Decimal payout math and hard policy rules (Phase 3)."""
        result = evaluate_claim_with_hard_rules(
            extracted_claim=state["extracted_claim"],
            remaining_starting_policy_share=state.get(
                "remaining_starting_policy_share", Decimal("0.00")
            ),
            visit_fee=state.get("visit_fee", Decimal("0.00")),
            remaining_policy_limit=state.get("remaining_policy_limit"),
            matched_policy_rules=state.get("matched_policy_rules", []),
        )
        steps = [*state.get("steps_completed", []), "compute_payout"]
        return {
            "payout_result": result,
            "requires_human_approval": result.needs_human_review,
            "steps_completed": steps,
        }

    def route_after_payout(
        state: ClaimGraphState,
    ) -> Literal["hitl_gate", "finalize"]:
        """Code-controlled compliance gate: >$2,500 / duplicates / appeals go to hitl_gate."""
        if state["payout_result"].needs_human_review:
            return "hitl_gate"
        return "finalize"

    async def hitl_gate(state: ClaimGraphState) -> dict[str, Any]:
        """Step 5: Pause with LangGraph interrupt() when checkpointer is active, then apply human decision."""
        result = state["payout_result"]
        steps = [*state.get("steps_completed", []), "hitl_gate"]

        if checkpointer is None:
            return {
                "requires_human_approval": result.needs_human_review,
                "steps_completed": steps,
            }

        review_response = interrupt(
            {
                "claim_id": result.claim_id,
                "status": result.status,
                "total_user_bill": str(result.total_user_bill),
                "insurance_pay": str(result.insurance_pay),
                "checks_done": result.checks_done,
            }
        )

        decision_str = str(review_response.get("decision", "denied")).lower()
        auditor_id = str(review_response.get("auditor_id", "unknown_auditor"))
        final_status: Literal["approved", "denied"] = (
            "approved" if decision_str == "approved" else "denied"
        )

        updated_result = result.model_copy(
            update={
                "status": final_status,
                "needs_human_review": False,
                "checks_done": [
                    *result.checks_done,
                    f"Senior Auditor ({auditor_id}) decision: {final_status}.",
                ],
            }
        )
        return {
            "payout_result": updated_result,
            "human_decision": final_status,
            "auditor_id": auditor_id,
            "requires_human_approval": False,
            "steps_completed": steps,
        }

    async def finalize(state: ClaimGraphState) -> dict[str, Any]:
        """Step 6: Mark workflow complete and preserve final ClaimPayoutResult (or error)."""
        steps = [*state.get("steps_completed", []), "finalize"]
        return {
            "steps_completed": steps,
        }

    graph = StateGraph(ClaimGraphState)
    graph.add_node("retrieve_clauses", retrieve_clauses)
    graph.add_node("extract_items", extract_items)
    graph.add_node("query_history", query_history)
    graph.add_node("compute_payout", compute_payout)
    graph.add_node("hitl_gate", hitl_gate)
    graph.add_node("finalize", finalize)

    graph.add_edge(START, "retrieve_clauses")
    graph.add_edge("retrieve_clauses", "extract_items")
    graph.add_conditional_edges("extract_items", route_after_extract)
    graph.add_edge("query_history", "compute_payout")
    graph.add_conditional_edges("compute_payout", route_after_payout)
    graph.add_edge("hitl_gate", "finalize")
    graph.add_edge("finalize", END)

    return graph.compile(checkpointer=checkpointer)
