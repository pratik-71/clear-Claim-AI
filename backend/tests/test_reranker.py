"""
What this file does: Tests Precision Reranking (`Top-50 -> Top-5`), Parent lookup, and citation formatting (`8.3`).
Where data comes from: Sample `FusedSearchCandidate` items, a fake Cross-Encoder scorer, and a stubbed `AsyncSession`.
What we do: Verifies top-N selection, deduplication of shared Parents, and `PolicyDataExtract` citations.
What we pass next: Reports pass/fail results via `pytest` offline.
"""

from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest

from app.schemas.llm_schemas.policy_extract_schema import PolicyDataExtract
from app.services.retrieval.reranker import rerank_and_load_parents, rerank_candidates
from app.services.retrieval.rrf_merge import FusedSearchCandidate


class _FakeCrossEncoderScorer:
    def score_pairs(self, query: str, passages: list[str]) -> list[float]:
        # Give highest score to passages mentioning "73721" and "prior auth"
        scores: list[float] = []
        for text in passages:
            lowered = text.lower()
            if "73721" in lowered and "prior auth" in lowered:
                scores.append(0.98)
            elif "73721" in lowered:
                scores.append(0.75)
            else:
                scores.append(0.15)
        return scores


class _FakeScalarResult:
    def __init__(self, items: list[Any]) -> None:
        self._items = items

    def all(self) -> list[Any]:
        return self._items


class _FakeExecuteResult:
    def __init__(self, items: list[Any]) -> None:
        self._items = items

    def scalars(self) -> _FakeScalarResult:
        return _FakeScalarResult(self._items)


class _FakeAsyncSession:
    def __init__(self, parents: list[Any]) -> None:
        self._parents = parents

    async def execute(self, stmt: Any) -> _FakeExecuteResult:
        return _FakeExecuteResult(self._parents)


def _candidate(chunk_id: str, parent_id: str, text: str, rrf_score: float = 0.02) -> FusedSearchCandidate:
    return FusedSearchCandidate(
        chunk_id=chunk_id,
        parent_id=parent_id,
        policy_id="POL-2026",
        section_title="Imaging & Prior Auth",
        page_number=14,
        effective_date=date(2026, 1, 1),
        content_markdown=text,
        rrf_score=rrf_score,
        vector_rank=1,
        keyword_rank=1,
    )


def test_rerank_candidates_picks_top_n_by_cross_encoder_score() -> None:
    candidates = [
        _candidate("c1", "p1", "General outpatient visit rules."),
        _candidate("c2", "p2", "CPT 73721 Knee MRI requires prior auth."),
        _candidate("c3", "p3", "CPT 73721 fee limit is $1,500."),
    ]

    top = rerank_candidates(
        query="Does CPT 73721 require prior auth?",
        candidates=candidates,
        scorer=_FakeCrossEncoderScorer(),
        top_n=2,
    )

    assert len(top) == 2
    assert top[0].candidate.chunk_id == "c2"
    assert top[0].rerank_score == pytest.approx(0.98)
    assert top[1].candidate.chunk_id == "c3"


@pytest.mark.anyio
async def test_rerank_and_load_parents_deduplicates_shared_parent_and_builds_citations() -> None:
    candidates = [
        _candidate("c1", "POL-2026::p14", "CPT 73721 Knee MRI requires prior auth."),
        _candidate("c2", "POL-2026::p14", "CPT 73721 max allowed $1,500."),
        _candidate("c3", "POL-2026::p20", "Unrelated dental rule."),
    ]
    parent_14 = SimpleNamespace(
        parent_id="POL-2026::p14",
        policy_id="POL-2026",
        section_title="Imaging & Prior Auth",
        page_start=14,
        page_end=15,
        effective_date=date(2026, 1, 1),
        content_markdown="Full Section: CPT 73721 Knee MRI requires prior auth. Max allowed $1,500.",
    )
    parent_20 = SimpleNamespace(
        parent_id="POL-2026::p20",
        policy_id="POL-2026",
        section_title="Dental",
        page_start=20,
        page_end=20,
        effective_date=date(2026, 1, 1),
        content_markdown="Unrelated dental rule.",
    )

    contexts = await rerank_and_load_parents(
        session=_FakeAsyncSession([parent_14, parent_20]),  # type: ignore[arg-type]
        query="Does CPT 73721 require prior auth?",
        candidates=candidates,
        scorer=_FakeCrossEncoderScorer(),
        top_n=3,
    )

    # c1 and c2 share POL-2026::p14, so it should appear once with both child IDs
    assert len(contexts) == 2
    assert contexts[0].parent_id == "POL-2026::p14"
    assert contexts[0].matched_child_ids == ("c1", "c2")
    assert "Full Section:" in contexts[0].content_markdown
    assert isinstance(contexts[0].citation, PolicyDataExtract)
    assert contexts[0].citation.page_number == 14
    assert contexts[0].citation.section_title == "Imaging & Prior Auth"
