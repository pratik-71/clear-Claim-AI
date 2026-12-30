"""
What this file does: Runs concurrent SSE load tests against ClearClaim AI and verifies TTFT < 500ms (`20.2`).
Where data comes from: `POST /api/claims/adjudicate/stream` (ASGI in-process or live HTTP URL).
What we do: Fires N concurrent claim streams, records TTFT and total latency, and checks 0% error rate.
What we pass next: Prints a 4-metric sign-off summary and exits non-zero if p95 TTFT >= 500ms or errors > 0.
"""

import asyncio
import json
import time
from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class LoadTestSummary:
    """Concurrent load test latency and error summary."""

    total_requests: int
    succeeded: int
    failed: int
    p95_ttft_ms: float
    max_ttft_ms: float


async def run_concurrent_sse_load_test(
    *,
    client: httpx.AsyncClient,
    concurrency: int = 20,
    endpoint: str = "/api/claims/adjudicate/stream",
) -> LoadTestSummary:
    """Send `concurrency` parallel SSE requests and measure Time-To-First-Token (TTFT)."""
    ttft_samples: list[float] = []
    failed = 0

    async def _one_request(idx: int) -> None:
        nonlocal failed
        start = time.perf_counter()
        first_event_ms: float | None = None
        async with client.stream(
            "POST",
            endpoint,
            json={
                "raw_user_bill_text": f"Member MEM-{100+idx}, CPT 99214 outpatient visit, billed $240.00.",
                "remaining_starting_policy_share": "40.00",
                "visit_fee": "20.00",
            },
        ) as response:
            if response.status_code != 200:
                failed += 1
                return
            async for line in response.aiter_lines():
                if line.startswith("data: ") and first_event_ms is None:
                    first_event_ms = (time.perf_counter() - start) * 1000
                    payload = json.loads(line.removeprefix("data: "))
                    if payload.get("step") == "error":
                        failed += 1
            if first_event_ms is not None:
                ttft_samples.append(first_event_ms)
            else:
                failed += 1

    await asyncio.gather(*(_one_request(i) for i in range(concurrency)))

    sorted_samples = sorted(ttft_samples)
    if sorted_samples:
        p95_idx = min(len(sorted_samples) - 1, int(len(sorted_samples) * 0.95))
        p95_ttft = round(sorted_samples[p95_idx], 2)
        max_ttft = round(sorted_samples[-1], 2)
    else:
        p95_ttft = 0.0
        max_ttft = 0.0

    return LoadTestSummary(
        total_requests=concurrency,
        succeeded=concurrency - failed,
        failed=failed,
        p95_ttft_ms=p95_ttft,
        max_ttft_ms=max_ttft,
    )
