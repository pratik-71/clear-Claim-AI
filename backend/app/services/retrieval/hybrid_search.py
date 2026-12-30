"""
What this file does: Runs dual Postgres searches on `policy_chunks`: Meaning Search (HNSW vector) + Exact Word Search (GIN tsvector).
Where data comes from: User claim query + `policy_id`, searching rows stored in `policy_chunks` (`7.2` / `7.3`).
What we do: Fetches up to top 50 vector matches and top 50 keyword matches inside the target `policy_id`.
What we pass next: Returns `HybridSearchResults` (`vector_matches` + `keyword_matches`) to RRF merging (`8.2`).
"""

from dataclasses import dataclass
from datetime import date
from typing import Literal

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PolicyChunk
from app.services.etl.embedder import BatchPolicyEmbedder

DEFAULT_TOP_K = 50


@dataclass(frozen=True)
class SearchMatch:
    """Single ranked candidate chunk returned by either vector or keyword search."""

    chunk_id: str
    parent_id: str
    policy_id: str
    section_title: str
    page_number: int
    effective_date: date | None
    content_markdown: str
    rank: int
    score: float
    source: Literal["vector", "keyword"]


@dataclass(frozen=True)
class HybridSearchResults:
    """Top-K results from both Meaning (vector) and Exact Word (keyword) searches."""

    query: str
    policy_id: str
    vector_matches: list[SearchMatch]
    keyword_matches: list[SearchMatch]


def build_vector_search_query(
    query_embedding: list[float],
    policy_id: str,
    limit: int = DEFAULT_TOP_K,
    tenant_id: str | None = None,
) -> Select[tuple[PolicyChunk, float]]:
    """Build SQLAlchemy query for top-K cosine similarity matches using HNSW."""
    distance_expr = PolicyChunk.embedding.cosine_distance(query_embedding).label(
        "cosine_distance"
    )
    conditions = [
        PolicyChunk.policy_id == policy_id,
        PolicyChunk.embedding.is_not(None),
    ]
    if tenant_id is not None:
        conditions.append(PolicyChunk.tenant_id == tenant_id)
    return (
        select(PolicyChunk, distance_expr)
        .where(*conditions)
        .order_by(distance_expr.asc())
        .limit(limit)
    )


def build_keyword_search_query(
    query_text: str,
    policy_id: str,
    limit: int = DEFAULT_TOP_K,
    tenant_id: str | None = None,
) -> Select[tuple[PolicyChunk, float]]:
    """Build SQLAlchemy query for top-K full-text matches using GIN `search_vector`."""
    ts_query = func.websearch_to_tsquery("english", query_text)
    rank_expr = func.ts_rank_cd(PolicyChunk.search_vector, ts_query).label(
        "keyword_rank"
    )
    conditions = [
        PolicyChunk.policy_id == policy_id,
        PolicyChunk.search_vector.op("@@")(ts_query),
    ]
    if tenant_id is not None:
        conditions.append(PolicyChunk.tenant_id == tenant_id)
    return (
        select(PolicyChunk, rank_expr)
        .where(*conditions)
        .order_by(rank_expr.desc())
        .limit(limit)
    )


async def search_vector_top_k(
    session: AsyncSession,
    query_embedding: list[float],
    policy_id: str,
    limit: int = DEFAULT_TOP_K,
    tenant_id: str | None = None,
) -> list[SearchMatch]:
    """Fetch top-K meaning matches from Postgres `policy_chunks`."""
    if not query_embedding:
        return []

    stmt = build_vector_search_query(
        query_embedding=query_embedding,
        policy_id=policy_id,
        limit=limit,
        tenant_id=tenant_id,
    )
    rows = (await session.execute(stmt)).all()

    matches: list[SearchMatch] = []
    for rank_idx, (chunk, cosine_distance) in enumerate(rows, start=1):
        similarity = max(0.0, 1.0 - float(cosine_distance))
        matches.append(
            SearchMatch(
                chunk_id=chunk.chunk_id,
                parent_id=chunk.parent_id,
                policy_id=chunk.policy_id,
                section_title=chunk.section_title,
                page_number=chunk.page_number,
                effective_date=chunk.effective_date,
                content_markdown=chunk.content_markdown,
                rank=rank_idx,
                score=similarity,
                source="vector",
            )
        )
    return matches


async def search_keyword_top_k(
    session: AsyncSession,
    query_text: str,
    policy_id: str,
    limit: int = DEFAULT_TOP_K,
    tenant_id: str | None = None,
) -> list[SearchMatch]:
    """Fetch top-K exact word / CPT code matches from Postgres `policy_chunks`."""
    cleaned_query = query_text.strip()
    if not cleaned_query:
        return []

    stmt = build_keyword_search_query(
        query_text=cleaned_query,
        policy_id=policy_id,
        limit=limit,
        tenant_id=tenant_id,
    )
    rows = (await session.execute(stmt)).all()

    matches: list[SearchMatch] = []
    for rank_idx, (chunk, kw_score) in enumerate(rows, start=1):
        matches.append(
            SearchMatch(
                chunk_id=chunk.chunk_id,
                parent_id=chunk.parent_id,
                policy_id=chunk.policy_id,
                section_title=chunk.section_title,
                page_number=chunk.page_number,
                effective_date=chunk.effective_date,
                content_markdown=chunk.content_markdown,
                rank=rank_idx,
                score=float(kw_score),
                source="keyword",
            )
        )
    return matches


async def run_hybrid_search(
    session: AsyncSession,
    query_text: str,
    policy_id: str,
    *,
    tenant_id: str | None = None,
    embedder: BatchPolicyEmbedder | None = None,
    query_embedding: list[float] | None = None,
    top_k: int = DEFAULT_TOP_K,
) -> HybridSearchResults:
    """Run both Meaning Search (HNSW) and Exact Word Search (GIN) for a policy."""
    cleaned_query = query_text.strip()
    if not cleaned_query:
        raise ValueError("query_text cannot be empty.")

    if query_embedding is None:
        active_embedder = embedder or BatchPolicyEmbedder()
        embeddings = await active_embedder.embed_texts_with_retry([cleaned_query])
        query_embedding = embeddings[0]

    vector_matches = await search_vector_top_k(
        session=session,
        query_embedding=query_embedding,
        policy_id=policy_id,
        limit=top_k,
        tenant_id=tenant_id,
    )
    keyword_matches = await search_keyword_top_k(
        session=session,
        query_text=cleaned_query,
        policy_id=policy_id,
        limit=top_k,
        tenant_id=tenant_id,
    )

    return HybridSearchResults(
        query=cleaned_query,
        policy_id=policy_id,
        vector_matches=vector_matches,
        keyword_matches=keyword_matches,
    )
