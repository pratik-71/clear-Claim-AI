"""
What this file does: Tests hybrid search SQL generation and ranking (`8.1`).
Where data comes from: Sample `PolicyChunk` rows and an in-memory async session stub.
What we do: Verifies Postgres HNSW/GIN SQL compilation, `policy_id` filtering, and ranked `SearchMatch` output.
What we pass next: Reports pass/fail results via `pytest` without requiring a live Postgres server.
"""

from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.dialects import postgresql

from app.db.models import PolicyChunk
from app.services.retrieval.hybrid_search import (
    build_keyword_search_query,
    build_vector_search_query,
    run_hybrid_search,
)


def test_vector_and_keyword_queries_compile_to_postgres_sql() -> None:
    vec_stmt = build_vector_search_query(
        query_embedding=[0.1] * 1536,
        policy_id="POL-2026",
        limit=50,
    )
    vec_sql = str(
        vec_stmt.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": False},
        )
    )
    assert "policy_chunks" in vec_sql
    assert "policy_chunks.policy_id =" in vec_sql
    assert "<=>" in vec_sql
    assert "LIMIT" in vec_sql

    kw_stmt = build_keyword_search_query(
        query_text="CPT 73721 knee scan prior auth",
        policy_id="POL-2026",
        limit=50,
    )
    kw_sql = str(
        kw_stmt.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": False},
        )
    )
    assert "websearch_to_tsquery" in kw_sql
    assert "ts_rank_cd" in kw_sql
    assert "@@" in kw_sql
    assert "policy_chunks.policy_id =" in kw_sql


class _FakeExecuteResult:
    def __init__(self, rows: list[tuple[Any, float]]) -> None:
        self._rows = rows

    def all(self) -> list[tuple[Any, float]]:
        return self._rows


class _FakeAsyncSession:
    def __init__(self, vector_rows: list[tuple[Any, float]], keyword_rows: list[tuple[Any, float]]) -> None:
        self._responses = [
            _FakeExecuteResult(vector_rows),
            _FakeExecuteResult(keyword_rows),
        ]
        self.statements: list[Any] = []

    async def execute(self, stmt: Any) -> _FakeExecuteResult:
        self.statements.append(stmt)
        return self._responses.pop(0)


class _FakeEmbedder:
    async def embed_texts_with_retry(self, texts: list[str]) -> list[list[float]]:
        return [[0.25] * 1536 for _ in texts]


@pytest.mark.anyio
async def test_run_hybrid_search_returns_ranked_vector_and_keyword_lists() -> None:
    chunk_a = SimpleNamespace(
        chunk_id="POL-2026::p1::c1",
        parent_id="POL-2026::p1",
        policy_id="POL-2026",
        section_title="Imaging",
        page_number=2,
        effective_date=date(2026, 1, 1),
        content_markdown="Knee MRI requires prior auth.",
    )
    chunk_b = SimpleNamespace(
        chunk_id="POL-2026::p1::c2",
        parent_id="POL-2026::p1",
        policy_id="POL-2026",
        section_title="Imaging",
        page_number=2,
        effective_date=date(2026, 1, 1),
        content_markdown="| 73721 | Knee MRI | Yes | $1,500 |",
    )

    fake_session = _FakeAsyncSession(
        vector_rows=[(chunk_a, 0.12), (chunk_b, 0.25)],
        keyword_rows=[(chunk_b, 0.91)],
    )

    results = await run_hybrid_search(
        session=fake_session,  # type: ignore[arg-type]
        query_text="CPT 73721 knee scan",
        policy_id="POL-2026",
        embedder=_FakeEmbedder(),  # type: ignore[arg-type]
        top_k=50,
    )

    assert len(results.vector_matches) == 2
    assert results.vector_matches[0].chunk_id == "POL-2026::p1::c1"
    assert results.vector_matches[0].rank == 1
    assert results.vector_matches[0].score == pytest.approx(0.88)

    assert len(results.keyword_matches) == 1
    assert results.keyword_matches[0].chunk_id == "POL-2026::p1::c2"
    assert results.keyword_matches[0].rank == 1
    assert results.keyword_matches[0].source == "keyword"
