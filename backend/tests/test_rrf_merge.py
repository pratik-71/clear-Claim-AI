"""
What this file does: Tests Reciprocal Rank Fusion (RRF) merging (`8.2`).
Where data comes from: Sample `SearchMatch` lists from HNSW vector and GIN keyword searches.
What we do: Verifies `1 / (60 + rank)` scoring, deduplication, and that dual-matched chunks rise to #1.
What we pass next: Reports pass/fail results via `pytest` offline.
"""

from datetime import date

import pytest

from app.services.retrieval.hybrid_search import SearchMatch
from app.services.retrieval.rrf_merge import merge_with_rrf


def _make_match(chunk_id: str, rank: int, source: str) -> SearchMatch:
    return SearchMatch(
        chunk_id=chunk_id,
        parent_id="POL-2026::p1",
        policy_id="POL-2026",
        section_title="Imaging",
        page_number=2,
        effective_date=date(2026, 1, 1),
        content_markdown=f"Content for {chunk_id}",
        rank=rank,
        score=0.9,
        source=source,  # type: ignore[arg-type]
    )


def test_rrf_boosts_chunks_found_in_both_lists_and_deduplicates() -> None:
    vector_matches = [
        _make_match("chunk_a", rank=1, source="vector"),
        _make_match("chunk_b", rank=2, source="vector"),
    ]
    keyword_matches = [
        _make_match("chunk_b", rank=1, source="keyword"),
        _make_match("chunk_c", rank=2, source="keyword"),
    ]

    fused = merge_with_rrf(vector_matches, keyword_matches, k=60, limit=50)

    assert len(fused) == 3
    assert fused[0].chunk_id == "chunk_b"
    assert fused[0].vector_rank == 2
    assert fused[0].keyword_rank == 1
    assert fused[0].rrf_score == pytest.approx((1 / 62) + (1 / 61))


def test_rrf_respects_limit() -> None:
    vector_matches = [_make_match(f"v_{i}", rank=i, source="vector") for i in range(1, 6)]
    keyword_matches = [_make_match(f"k_{i}", rank=i, source="keyword") for i in range(1, 6)]

    fused = merge_with_rrf(vector_matches, keyword_matches, limit=4)
    assert len(fused) == 4
