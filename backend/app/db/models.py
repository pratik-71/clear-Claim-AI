"""
What this file does: Defines SQLAlchemy database table models for `policy_parents` and `policy_chunks`.
Where data comes from: Chunked policy sections from `services/etl/chunker.py` and vectors from `embedder.py`.
What we do: Maps Parent sections (text only) and Child chunks (pgvector HNSW + tsvector GIN dual search).
What we pass next: Used by Alembic migrations (`7.2`) and database queries/retrievers.
"""

from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

EMBEDDING_DIMENSIONS = 1536


class Base(DeclarativeBase):
    """Base class for all SQLAlchemy ORM models."""


class PolicyParent(Base):
    """Larger policy section (~1,200 tokens) stored without vectors for full AI context."""

    __tablename__ = "policy_parents"

    parent_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default="default", index=True
    )
    policy_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    section_title: Mapped[str] = mapped_column(String(255), nullable=False)
    page_start: Mapped[int] = mapped_column(Integer, nullable=False)
    page_end: Mapped[int] = mapped_column(Integer, nullable=False)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    content_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    chunks: Mapped[list["PolicyChunk"]] = relationship(
        back_populates="parent",
        cascade="all, delete-orphan",
    )


class PolicyChunk(Base):
    """Small searchable snippet (~250 tokens) with both pgvector HNSW and tsvector GIN indexes."""

    __tablename__ = "policy_chunks"

    chunk_id: Mapped[str] = mapped_column(String(160), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default="default", index=True
    )
    parent_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("policy_parents.parent_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    policy_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    section_title: Mapped[str] = mapped_column(String(255), nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, nullable=False)
    content_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(
        Vector(EMBEDDING_DIMENSIONS), nullable=True
    )
    search_vector: Mapped[str | None] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', content_markdown)", persisted=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    parent: Mapped[PolicyParent] = relationship(back_populates="chunks")

    __table_args__ = (
        Index(
            "ix_policy_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index(
            "ix_policy_chunks_search_vector_gin",
            "search_vector",
            postgresql_using="gin",
        ),
    )


class ClaimHistoryRecord(Base):
    """Historical claim records readable by `mcp_readonly` for Text-to-SQL lookups."""

    __tablename__ = "claim_history"

    claim_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    member_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    policy_id: Mapped[str] = mapped_column(String(64), nullable=False)
    cpt_code: Mapped[str] = mapped_column(String(16), nullable=False)
    service_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    insurance_pay: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)


class DeductibleRemainingRecord(Base):
    """Member deductible & annual cap balances readable by `mcp_readonly`."""

    __tablename__ = "deductible_remaining"

    member_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    policy_id: Mapped[str] = mapped_column(String(64), nullable=False)
    remaining_starting_policy_share: Mapped[float] = mapped_column(
        Numeric(12, 2), nullable=False
    )
    visit_fee: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    remaining_policy_limit: Mapped[float | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )


class PayoutDisbursement(Base):
    """Idempotent payout ledger ensuring each claim/idempotency_key is paid at most once."""

    __tablename__ = "payout_disbursements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default="default", index=True
    )
    member_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    adjuster_id: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(
        String(128), nullable=False, unique=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PayoutAuditLog(Base):
    """Append-only finance audit log recording every payout event."""

    __tablename__ = "payout_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    claim_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default="default", index=True
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    adjuster_id: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class PiiTokenVaultEntry(Base):
    """Stores placeholder -> real PII mappings inside Postgres for authorized rehydration."""

    __tablename__ = "pii_token_vault"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    vault_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), nullable=False, server_default="default", index=True
    )
    placeholder: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    original_value: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
