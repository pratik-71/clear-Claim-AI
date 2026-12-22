"""
What this file does: Tests batch embedding and retry/backoff logic (`7.3`).
Where data comes from: Sample `PolicyChildChunk` items and an in-memory fake OpenAI embeddings client.
What we do: Verifies batch splitting, automatic retry after `RateLimitError`, and failure after max retries.
What we pass next: Reports pass/fail results via `pytest` without calling OpenAI.
"""

from datetime import date
from types import SimpleNamespace

import httpx
import pytest
from openai import RateLimitError

from app.services.etl.chunker import PolicyChildChunk
from app.services.etl.embedder import (
    BatchPolicyEmbedder,
    EmbeddingBatchFailedError,
)


def _make_rate_limit_error() -> RateLimitError:
    request = httpx.Request("POST", "https://api.openai.com/v1/embeddings")
    response = httpx.Response(429, request=request)
    return RateLimitError("Rate limit exceeded", response=response, body=None)


class _FakeEmbeddingsAPI:
    def __init__(self, fail_times: int = 0) -> None:
        self.fail_times = fail_times
        self.calls: list[list[str]] = []

    async def create(self, *, model: str, input: list[str]) -> SimpleNamespace:
        self.calls.append(list(input))
        if len(self.calls) <= self.fail_times:
            raise _make_rate_limit_error()

        data = [
            SimpleNamespace(embedding=[float(idx + 1)] * 1536)
            for idx, _ in enumerate(input)
        ]
        return SimpleNamespace(data=data)


class _FakeOpenAIClient:
    def __init__(self, fail_times: int = 0) -> None:
        self.embeddings = _FakeEmbeddingsAPI(fail_times=fail_times)


def _sample_children(count: int) -> list[PolicyChildChunk]:
    return [
        PolicyChildChunk(
            chunk_id=f"POL-2026::p1::c{i}",
            parent_id="POL-2026::p1",
            policy_id="POL-2026",
            section_title="Imaging",
            page_number=2,
            effective_date=date(2026, 1, 1),
            chunk_index=i,
            token_count=20,
            content_markdown=f"Rule {i}: CPT 73721 Knee MRI requires prior auth.",
        )
        for i in range(1, count + 1)
    ]


@pytest.mark.anyio
async def test_embed_child_chunks_batches_and_retries_on_rate_limit() -> None:
    fake_client = _FakeOpenAIClient(fail_times=1)
    embedder = BatchPolicyEmbedder(
        openai_client=fake_client,  # type: ignore[arg-type]
        batch_size=2,
        max_retries=2,
        base_delay_seconds=0.001,
    )

    children = _sample_children(3)
    results = await embedder.embed_child_chunks(children)

    assert len(results) == 3
    assert len(results[0].embedding) == 1536
    # Batch 1 failed once then succeeded (2 calls), Batch 2 succeeded (1 call)
    assert len(fake_client.embeddings.calls) == 3
    assert len(fake_client.embeddings.calls[0]) == 2
    assert len(fake_client.embeddings.calls[2]) == 1


@pytest.mark.anyio
async def test_embed_child_chunks_raises_after_exhausting_retries() -> None:
    fake_client = _FakeOpenAIClient(fail_times=5)
    embedder = BatchPolicyEmbedder(
        openai_client=fake_client,  # type: ignore[arg-type]
        batch_size=2,
        max_retries=1,
        base_delay_seconds=0.001,
    )

    with pytest.raises(EmbeddingBatchFailedError):
        await embedder.embed_child_chunks(_sample_children(2))
