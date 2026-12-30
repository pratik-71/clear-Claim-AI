"""
What this file does: Exposes `POST /api/claims/adjudicate/stream` using Server-Sent Events (SSE).
Where data comes from: Claim text and policy limits from the client request body.
What we do: Routes the model, tracks TTFT speed, enforces timeouts/disconnect cleanup, and streams steps live.
What we pass next: Streams `started`, `extracted`, `math_done`, and `decision_card` events to the frontend.
"""

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from app.services.llm.choose_openai_model import choose_openai_model_for_claim
from app.services.llm.extract_details_from_claim import (
    ClaimBillExtractor,
    ClaimExtractionFailedError,
)
from app.services.observability.langfuse_tracer import (
    CLAIM_EXTRACTION_PROMPT_V1,
    ClaimTraceRecorder,
)
from app.services.payout_and_rules.check_hard_policy_rules import (
    evaluate_claim_with_hard_rules,
)
from app.services.security.guardrails import ClaimGuardrails

logger = logging.getLogger(__name__)

DEFAULT_EXTRACTION_TIMEOUT_SECONDS = 30.0
TARGET_TTFT_MS = 500.0

router = APIRouter(prefix="/api/claims", tags=["claims"])


class AdjudicateClaimStreamRequest(BaseModel):
    """Input payload for streaming claim adjudication."""

    model_config = ConfigDict(str_strip_whitespace=True)

    raw_user_bill_text: str = Field(..., min_length=1)
    is_appeal: bool = False
    has_complex_dispute: bool = False
    remaining_starting_policy_share: Decimal = Field(
        default=Decimal("0.00"), ge=Decimal("0"), max_digits=12, decimal_places=2
    )
    visit_fee: Decimal = Field(
        default=Decimal("0.00"), ge=Decimal("0"), max_digits=12, decimal_places=2
    )
    remaining_policy_limit: Decimal | None = Field(
        default=None, ge=Decimal("0"), max_digits=12, decimal_places=2
    )


def get_claim_extractor() -> ClaimBillExtractor:
    """Provide the default ClaimBillExtractor (overridable in tests)."""
    return ClaimBillExtractor()


def get_extraction_timeout_seconds() -> float:
    """Provide the AI extraction timeout in seconds (overridable in tests)."""
    return DEFAULT_EXTRACTION_TIMEOUT_SECONDS


def format_sse_event(event_name: str, payload: dict[str, Any]) -> str:
    """Serialize one Server-Sent Event frame."""
    return f"event: {event_name}\ndata: {json.dumps(payload)}\n\n"


@router.post("/adjudicate/stream")
async def adjudicate_claim_stream(
    http_request: Request,
    request: AdjudicateClaimStreamRequest,
    extractor: Annotated[ClaimBillExtractor, Depends(get_claim_extractor)],
    extraction_timeout_seconds: Annotated[
        float, Depends(get_extraction_timeout_seconds)
    ],
) -> StreamingResponse:
    """Stream live claim adjudication steps with timeouts, disconnect cleanup, and TTFT logging."""
    stream_start = time.perf_counter()
    tracer = ClaimTraceRecorder(
        trace_name="claim_adjudicate_stream",
        metadata={"is_appeal": request.is_appeal, "has_complex_dispute": request.has_complex_dispute},
    )

    async def event_generator() -> AsyncIterator[str]:
        try:
            if await http_request.is_disconnected():
                logger.info("Client disconnected before stream started.")
                return

            with tracer.span("model_router") as router_meta:
                model_decision = choose_openai_model_for_claim(
                    raw_user_bill_text=request.raw_user_bill_text,
                    is_appeal=request.is_appeal,
                    has_complex_dispute=request.has_complex_dispute,
                )
                router_meta["model_name"] = model_decision.model_name
                router_meta["tier"] = model_decision.tier

            ttft_ms = round((time.perf_counter() - stream_start) * 1000, 2)
            if ttft_ms > TARGET_TTFT_MS:
                logger.warning("Stream TTFT %.2f ms exceeded %.0f ms target.", ttft_ms, TARGET_TTFT_MS)
            else:
                logger.info("Stream TTFT %.2f ms.", ttft_ms)

            yield format_sse_event(
                "started",
                {
                    "step": "started",
                    "model_name": model_decision.model_name,
                    "tier": model_decision.tier,
                    "reason": model_decision.reason,
                    "ttft_ms": ttft_ms,
                },
            )

            guardrails = ClaimGuardrails()
            input_check = guardrails.check_input(request.raw_user_bill_text)
            if not input_check.allowed:
                quarantined = guardrails.build_quarantined_result(
                    claim_id="QUARANTINED",
                    reason=input_check.reason or "Suspicious input detected.",
                )
                total_duration_ms = round((time.perf_counter() - stream_start) * 1000, 2)
                yield format_sse_event(
                    "decision_card",
                    {
                        "step": "decision_card",
                        "total_duration_ms": total_duration_ms,
                        "result": quarantined.model_dump(mode="json"),
                    },
                )
                return

            try:
                with tracer.span(
                    "llm_extraction",
                    prompt=CLAIM_EXTRACTION_PROMPT_V1,
                    model_name=model_decision.model_name,
                ) as extract_meta:
                    extracted_claim = await asyncio.wait_for(
                        extractor.extract_claim_from_text(
                            request.raw_user_bill_text,
                            is_appeal=request.is_appeal,
                            has_complex_dispute=request.has_complex_dispute,
                        ),
                        timeout=extraction_timeout_seconds,
                    )
                    extract_meta["claim_id"] = extracted_claim.claim_id
                    extract_meta["line_items"] = len(extracted_claim.line_items)
            except TimeoutError:
                logger.warning(
                    "Claim extraction timed out after %.2fs.",
                    extraction_timeout_seconds,
                )
                yield format_sse_event(
                    "error",
                    {
                        "step": "error",
                        "detail": f"Claim extraction timed out after {extraction_timeout_seconds}s.",
                    },
                )
                return
            except ClaimExtractionFailedError as exc:
                yield format_sse_event(
                    "error",
                    {"step": "error", "detail": str(exc)},
                )
                return

            if await http_request.is_disconnected():
                logger.info("Client disconnected after extraction; stopping stream.")
                return

            yield format_sse_event(
                "extracted",
                {
                    "step": "extracted",
                    "claim_id": extracted_claim.claim_id,
                    "line_item_count": len(extracted_claim.line_items),
                },
            )

            with tracer.span("hard_rules_math") as math_meta:
                result = evaluate_claim_with_hard_rules(
                    extracted_claim=extracted_claim,
                    remaining_starting_policy_share=request.remaining_starting_policy_share,
                    visit_fee=request.visit_fee,
                    remaining_policy_limit=request.remaining_policy_limit,
                )
                math_meta["status"] = result.status
                math_meta["insurance_pay"] = str(result.insurance_pay)

            yield format_sse_event(
                "math_done",
                {
                    "step": "math_done",
                    "status": result.status,
                    "total_user_bill": str(result.total_user_bill),
                    "insurance_pay": str(result.insurance_pay),
                    "needs_human_review": result.needs_human_review,
                },
            )

            total_duration_ms = round((time.perf_counter() - stream_start) * 1000, 2)
            logger.info("Stream completed in %.2f ms.", total_duration_ms)

            yield format_sse_event(
                "decision_card",
                {
                    "step": "decision_card",
                    "total_duration_ms": total_duration_ms,
                    "result": result.model_dump(mode="json"),
                },
            )
        except asyncio.CancelledError:
            logger.info("Claim stream cancelled because client disconnected.")
            raise
        finally:
            tracer.flush()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
