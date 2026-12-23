"""
What this file does: Merges HNSW vector matches and GIN keyword matches into one ranked list using Reciprocal Rank Fusion (RRF).
Where data comes from: `HybridSearchResults` (`vector_matches` + `keyword_matches`) from `hybrid_search.py`.
What we do: Scores each chunk by `1 / (k + rank)` (`k=60`), adds scores when a chunk appears in both lists, and deduplicates.
What we pass next: Returns the top 50 `FusedSearchCandidate` items to the Precision Reranker (`8.3`).
"""

from dataclasses import dataclass
from datetime import date

from app.services.retrieval.hybrid_search import SearchMatch

DEFAULT_RRF_K = 60
DEFAULT_RRF_LIMIT = 50


@dataclass(frozen=True)
class FusedSearchCandidate:
    """Deduplicated candidate chunk scored by Reciprocal Rank Fusion."""

    chunk_id: str
    parent_id: str
    policy_id: str
    section_title: str
    page_number: int
    effective_date: date | None
    content_markdown: str
    rrf_score: float
    vector_rank: int | None
    keyword_rank: int | None


def merge_with_rrf(
    vector_matches: list[SearchMatch],
    keyword_matches: list[SearchMatch],
    *,
    k: int = DEFAULT_RRF_K,
    limit: int = DEFAULT_RRF_LIMIT,
) -> list[FusedSearchCandidate]:
    """Combine HNSW vector and GIN keyword ranked lists fairly using RRF."""
    if k <= 0:
        raise ValueError("RRF constant k must be positive.")
    if limit <= 0:
        raise ValueError("limit must be positive.")

    combined: dict[str, dict[str, object]] = {}

    def _add_matches(matches: list[SearchMatch], is_vector: bool) -> None:
        for match in matches:
            contribution = 1.0 / (k + match.rank)
            entry = combined.get(match.chunk_id)
            if entry is None:
                combined[match.chunk_id] = {
                    "match": match,
                    "rrf_score": contribution,
                    "vector_rank": match.rank if is_vector else None,
                    "keyword_rank": None if is_vector else match.rank,
                }
            else:
                entry["rrf_score"] = float(entry["rrf_score"]) + contribution
                if is_vector and entry["vector_rank"] is None:
                    entry["vector_rank"] = match.rank
                elif not is_vector and entry["keyword_rank"] is None:
                    entry["keyword_rank"] = match.rank

    _add_matches(vector_matches, is_vector=True)
    _add_matches(keyword_matches, is_vector=False)

    fused = [
        FusedSearchCandidate(
            chunk_id=entry["match"].chunk_id,  # type: ignore[union-attr]
            parent_id=entry["match"].parent_id,  # type: ignore[union-attr]
            policy_id=entry["match"].policy_id,  # type: ignore[union-attr]
            section_title=entry["match"].section_title,  # type: ignore[union-attr]
            page_number=entry["match"].page_number,  # type: ignore[union-attr]
            effective_date=entry["match"].effective_date,  # type: ignore[union-attr]
            content_markdown=entry["match"].content_markdown,  # type: ignore[union-attr]
            rrf_score=float(entry["rrf_score"]),
            vector_rank=entry["vector_rank"],  # type: ignore[arg-type]
            keyword_rank=entry["keyword_rank"],  # type: ignore[arg-type]
        )
        for entry in combined.values()
    ]

    fused.sort(key=lambda item: (-item.rrf_score, item.chunk_id))
    return fused[:limit]
