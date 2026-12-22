"""
What this file does: Generates OpenAI embeddings in batches with automatic retry/backoff and prepares DB rows.
Where data comes from: `ChunkedPolicyResult` (`parents` + `children`) from `services/etl/chunker.py`.
What we do: Sends Child chunks in batches to `text-embedding-3-small`, pauses/retries on rate limits, and pairs vectors with chunks.
What we pass next: Saves `PolicyParent` and `PolicyChunk` (with vectors) into Postgres (`policy_parents` and `policy_chunks`).
"""

import asyncio
import logging
from dataclasses import dataclass

from openai import (
    APIConnectionError,
    APITimeoutError,
    AsyncOpenAI,
    InternalServerError,
    RateLimitError,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models import PolicyChunk, PolicyParent
from app.services.etl.chunker import ChunkedPolicyResult, PolicyChildChunk

logger = logging.getLogger(__name__)

DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"
DEFAULT_BATCH_SIZE = 100
DEFAULT_MAX_RETRIES = 4
DEFAULT_BASE_DELAY_SECONDS = 1.0


class EmbeddingBatchFailedError(RuntimeError):
    """Raised when batch embedding fails after exhausting all retries."""


@dataclass(frozen=True)
class EmbeddedPolicyChunk:
    """One Child chunk paired with its 1536-number embedding vector."""

    chunk: PolicyChildChunk
    embedding: list[float]


class BatchPolicyEmbedder:
    """Embeds Child chunks in batches with exponential backoff on rate limits."""

    def __init__(
        self,
        openai_client: AsyncOpenAI | None = None,
        model_name: str = DEFAULT_EMBEDDING_MODEL,
        batch_size: int = DEFAULT_BATCH_SIZE,
        max_retries: int = DEFAULT_MAX_RETRIES,
        base_delay_seconds: float = DEFAULT_BASE_DELAY_SECONDS,
    ) -> None:
        if batch_size <= 0:
            raise ValueError("batch_size must be positive.")
        if max_retries < 0:
            raise ValueError("max_retries cannot be negative.")

        self.openai_client = openai_client or AsyncOpenAI(
            api_key=settings.OPENAI_API_KEY.get_secret_value()
        )
        self.model_name = model_name
        self.batch_size = batch_size
        self.max_retries = max_retries
        self.base_delay_seconds = base_delay_seconds

    async def embed_texts_with_retry(self, texts: list[str]) -> list[list[float]]:
        """Call OpenAI embeddings API for one batch, retrying on transient/rate-limit errors."""
        if not texts:
            return []

        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                response = await self.openai_client.embeddings.create(
                    model=self.model_name,
                    input=texts,
                )
                return [list(item.embedding) for item in response.data]
            except (
                RateLimitError,
                APITimeoutError,
                APIConnectionError,
                InternalServerError,
            ) as exc:
                last_error = exc
                if attempt >= self.max_retries:
                    break
                delay = self.base_delay_seconds * (2**attempt)
                logger.warning(
                    "Embedding batch hit %s (attempt %d/%d); retrying in %.2fs.",
                    type(exc).__name__,
                    attempt + 1,
                    self.max_retries + 1,
                    delay,
                )
                await asyncio.sleep(delay)

        raise EmbeddingBatchFailedError(
            f"Embedding batch failed after {self.max_retries + 1} attempts: {last_error}"
        ) from last_error

    async def embed_child_chunks(
        self, children: list[PolicyChildChunk]
    ) -> list[EmbeddedPolicyChunk]:
        """Split Child chunks into batches and return them paired with their vectors."""
        embedded: list[EmbeddedPolicyChunk] = []

        for start_idx in range(0, len(children), self.batch_size):
            batch = children[start_idx : start_idx + self.batch_size]
            vectors = await self.embed_texts_with_retry(
                [item.content_markdown for item in batch]
            )
            if len(vectors) != len(batch):
                raise EmbeddingBatchFailedError(
                    f"Expected {len(batch)} embeddings, got {len(vectors)}."
                )
            for chunk_item, vector in zip(batch, vectors, strict=True):
                embedded.append(EmbeddedPolicyChunk(chunk=chunk_item, embedding=vector))

        return embedded


async def save_chunked_policy_to_db(
    session: AsyncSession,
    chunked_result: ChunkedPolicyResult,
    embedded_chunks: list[EmbeddedPolicyChunk],
) -> None:
    """Upsert Parent sections and embedded Child chunks into Postgres."""
    for parent in chunked_result.parents:
        await session.merge(
            PolicyParent(
                parent_id=parent.parent_id,
                policy_id=parent.policy_id,
                section_title=parent.section_title,
                page_start=parent.page_start,
                page_end=parent.page_end,
                effective_date=parent.effective_date,
                token_count=parent.token_count,
                content_markdown=parent.content_markdown,
            )
        )

    for item in embedded_chunks:
        chunk = item.chunk
        await session.merge(
            PolicyChunk(
                chunk_id=chunk.chunk_id,
                parent_id=chunk.parent_id,
                policy_id=chunk.policy_id,
                section_title=chunk.section_title,
                page_number=chunk.page_number,
                effective_date=chunk.effective_date,
                chunk_index=chunk.chunk_index,
                token_count=chunk.token_count,
                content_markdown=chunk.content_markdown,
                embedding=item.embedding,
            )
        )

    await session.flush()
