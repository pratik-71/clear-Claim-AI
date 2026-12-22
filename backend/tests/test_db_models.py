"""
What this file does: Tests SQLAlchemy dual-search models and Alembic offline SQL migration (`7.2`).
Where data comes from: `app.db.models` and `backend/alembic.ini`.
What we do: Verifies table columns, HNSW + GIN indexes, and that `alembic upgrade head --sql` generates valid Postgres DDL.
What we pass next: Reports pass/fail results via `pytest` without requiring a live Postgres server.
"""

from pathlib import Path

from alembic import command
from alembic.config import Config
from pytest import CaptureFixture

from app.db.models import Base, PolicyChunk, PolicyParent


def test_policy_tables_define_dual_search_indexes() -> None:
    assert "policy_parents" in Base.metadata.tables
    assert "policy_chunks" in Base.metadata.tables

    parent_cols = set(PolicyParent.__table__.columns.keys())
    assert {"parent_id", "policy_id", "section_title", "content_markdown"}.issubset(
        parent_cols
    )
    assert "embedding" not in parent_cols

    chunk_indexes = {idx.name: idx for idx in PolicyChunk.__table__.indexes}
    assert "ix_policy_chunks_embedding_hnsw" in chunk_indexes
    assert "ix_policy_chunks_search_vector_gin" in chunk_indexes


def test_alembic_offline_sql_generates_pgvector_and_gin_ddl(
    capsys: CaptureFixture[str],
) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))

    command.upgrade(alembic_cfg, "head", sql=True)
    generated_sql = capsys.readouterr().out

    assert "CREATE EXTENSION IF NOT EXISTS vector" in generated_sql
    assert "CREATE TABLE policy_parents" in generated_sql
    assert "CREATE TABLE policy_chunks" in generated_sql
    assert "USING hnsw" in generated_sql
    assert "USING gin" in generated_sql
