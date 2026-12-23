"""
What this file does: Reranks top-50 RRF candidates down to top-5 and loads their full Parent sections + citations.
Where data comes from: `FusedSearchCandidate` list from `rrf_merge.py` (`8.2`) and `policy_parents` in Postgres.
What we do: Scores `(query, chunk)` pairs with a Cross-Encoder, picks top 5, deduplicates `parent_id`, and formats `PolicyDataExtract` citations.
What we pass next: Returns `RetrievedPolicyContext` list for the LLM and `DecisionCard` proof citations.
"""

import re
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PolicyParent
from app.schemas.llm_schemas.policy_extract_schema import PolicyDataExtract
from app.services.retrieval.rrf_merge import FusedSearchCandidate

DEFAULT_RERANK_TOP_N = 5
TOKEN_SPLIT_REGEX = re.compile(r"[a-z0-9]+")


class RerankerScorerProtocol(Protocol):
    """Interface for scoring `(query, passage)` relevance pairs."""

    def score_pairs(self, query: str, passages: list[str]) -> list[float]:
        ...


class CrossEncoderReranker:
    """Local HuggingFace Cross-Encoder scorer (lazy-loaded on first use)."""

    def __init__(self, model_name: str = "BAAI/bge-reranker-base") -> None:
        self.model_name = model_name
        self._model: object | None = None

    def _get_model(self) -> object:
        if self._model is None:
            from sentence_transformers import CrossEncoder  # type: ignore[import-not-found]

            self._model = CrossEncoder(self.model_name)
        return self._model

    def score_pairs(self, query: str, passages: list[str]) -> list[float]:
        if not passages:
            return []
        model = self._get_model()
        pairs = [(query, passage) for passage in passages]
        raw_scores = model.predict(pairs)  # type: ignore[attr-defined]
        return [float(score) for score in raw_scores]


class TokenOverlapReranker:
    """Lightweight offline scorer fallback when no Cross-Encoder model is loaded."""

    def score_pairs(self, query: str, passages: list[str]) -> list[float]:
        query_tokens = set(TOKEN_SPLIT_REGEX.findall(query.lower()))
        if not query_tokens:
            return [0.0 for _ in passages]

        scores: list[float] = []
        for passage in passages:
            passage_tokens = set(TOKEN_SPLIT_REGEX.findall(passage.lower()))
            overlap = len(query_tokens & passage_tokens)
            scores.append(overlap / len(query_tokens))
        return scores


@dataclass(frozen=True)
class RerankedCandidate:
    """One of the top-N candidates scored by the Precision Reranker."""

    candidate: FusedSearchCandidate
    rerank_score: float


@dataclass(frozen=True)
class RetrievedPolicyContext:
    """Full Parent section paired with its formatted citation for LLM + DecisionCard."""

    parent_id: str
    policy_id: str
    section_title: str
    page_start: int
    page_end: int
    effective_date: date | None
    content_markdown: str
    rerank_score: float
    matched_child_ids: tuple[str, ...]
    citation: PolicyDataExtract


def rerank_candidates(
    query: str,
    candidates: list[FusedSearchCandidate],
    *,
    scorer: RerankerScorerProtocol | None = None,
    top_n: int = DEFAULT_RERANK_TOP_N,
) -> list[RerankedCandidate]:
    """Score top-50 RRF candidates side-by-side with the query and return the top N."""
    if top_n <= 0:
        raise ValueError("top_n must be positive.")
    if not candidates:
        return []

    active_scorer = scorer or TokenOverlapReranker()
    passages = [item.content_markdown for item in candidates]
    scores = active_scorer.score_pairs(query, passages)
    if len(scores) != len(candidates):
        raise ValueError(
            f"Reranker returned {len(scores)} scores for {len(candidates)} candidates."
        )

    reranked = [
        RerankedCandidate(candidate=item, rerank_score=float(score))
        for item, score in zip(candidates, scores, strict=True)
    ]
    reranked.sort(
        key=lambda entry: (-entry.rerank_score, -entry.candidate.rrf_score, entry.candidate.chunk_id)
    )
    return reranked[:top_n]


async def fetch_parents_and_citations(
    session: AsyncSession,
    top_candidates: list[RerankedCandidate],
) -> list[RetrievedPolicyContext]:
    """Load deduplicated Parent sections from `policy_parents` and build `PolicyDataExtract` citations."""
    if not top_candidates:
        return []

    # Preserve rank order while grouping matched Child chunks under each unique parent_id
    ordered_parent_ids: list[str] = []
    best_by_parent: dict[str, RerankedCandidate] = {}
    child_ids_by_parent: dict[str, list[str]] = {}

    for entry in top_candidates:
        pid = entry.candidate.parent_id
        if pid not in best_by_parent:
            ordered_parent_ids.append(pid)
            best_by_parent[pid] = entry
            child_ids_by_parent[pid] = [entry.candidate.chunk_id]
        else:
            child_ids_by_parent[pid].append(entry.candidate.chunk_id)

    stmt = select(PolicyParent).where(PolicyParent.parent_id.in_(ordered_parent_ids))
    rows = (await session.execute(stmt)).scalars().all()
    parents_by_id = {parent.parent_id: parent for parent in rows}

    contexts: list[RetrievedPolicyContext] = []
    for pid in ordered_parent_ids:
        parent = parents_by_id.get(pid)
        best_entry = best_by_parent[pid]
        cand = best_entry.candidate

        if parent is not None:
            content = parent.content_markdown
            page_start = parent.page_start
            page_end = parent.page_end
            section_title = parent.section_title
            policy_id = parent.policy_id
            effective_date = parent.effective_date
        else:
            content = cand.content_markdown
            page_start = cand.page_number
            page_end = cand.page_number
            section_title = cand.section_title
            policy_id = cand.policy_id
            effective_date = cand.effective_date

        snippet = content.strip().replace("\n", " ")[:997]
        if len(content.strip()) > 997:
            snippet += "..."

        citation = PolicyDataExtract(
            policy_id=policy_id,
            page_number=max(1, page_start),
            section_title=section_title,
            rule_text=snippet or cand.content_markdown,
        )

        contexts.append(
            RetrievedPolicyContext(
                parent_id=pid,
                policy_id=policy_id,
                section_title=section_title,
                page_start=page_start,
                page_end=page_end,
                effective_date=effective_date,
                content_markdown=content,
                rerank_score=best_entry.rerank_score,
                matched_child_ids=tuple(child_ids_by_parent[pid]),
                citation=citation,
            )
        )

    return contexts


async def rerank_and_load_parents(
    session: AsyncSession,
    query: str,
    candidates: list[FusedSearchCandidate],
    *,
    scorer: RerankerScorerProtocol | None = None,
    top_n: int = DEFAULT_RERANK_TOP_N,
) -> list[RetrievedPolicyContext]:
    """Full 8.3 step: rerank top-50 -> top-5 and load deduplicated Parent sections + citations."""
    top_candidates = rerank_candidates(
        query=query,
        candidates=candidates,
        scorer=scorer,
        top_n=top_n,
    )
    return await fetch_parents_and_citations(session=session, top_candidates=top_candidates)
