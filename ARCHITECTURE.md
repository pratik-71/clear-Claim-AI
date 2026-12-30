# ClearClaim AI — System Architecture

## Overview
ClearClaim AI is a healthcare claims adjudication platform that combines **deterministic Python rules & Decimal money math**, **hybrid PostgreSQL RAG (`pgvector` + `tsvector`)**, **pausable LangGraph HITL workflows**, and **defense-in-depth security** (Presidio PII masking, Input/Output Guardrails, JWT RBAC, Postgres RLS, and Redis caching/rate limits).

## Core Flow
1. **Policy PDF Ingestion (Phases 6–7):**
   - `backend/app/services/etl/docling_parser.py` parses messy PDFs locally with Docling + OCR while keeping CPT tables intact.
   - `policy_tagger.py` skips unchanged PDFs via `sha256` and tags `policy_id`, `page_number`, `section_title`, and `effective_date`.
   - `chunker.py` splits sections into ~250-token Child chunks (`policy_chunks` with HNSW + GIN indexes) linked to ~1,200-token Parent sections (`policy_parents`).
   - `embedder.py` batches Child embeddings to `text-embedding-3-small` with exponential backoff.
2. **Live Claim Adjudication & Guardrails (Phases 2–5, 8–19):**
   - **Input Guardrails (`guardrails.py`):** Blocks prompt-injection attacks immediately (`blocked_suspicious`, `$0.00` paid).
   - **PII Redaction (`pii_redactor.py`):** Masks names, SSNs, phones, emails, MRNs, and Member IDs before any external OpenAI call.
   - **LangGraph Workflow (`claim_graph.py`):** Orchestrates `retrieve_clauses → extract_items → query_history → compute_payout → hitl_gate → finalize` with max-3 retry caps and Postgres checkpoints.
   - **Hybrid Search & Rerank (`hybrid_search.py`, `rrf_merge.py`, `reranker.py`):** Merges top-50 HNSW + top-50 GIN via RRF, reranks to top-5, and loads full Parent sections + citations.
   - **Deterministic Math & Rules (`calculate_claim_payout.py`, `check_hard_policy_rules.py`):** Computes exact `Decimal` payouts, checks active policy dates and duplicate CPTs, and pauses payouts `> $2,500` via `interrupt()`.
   - **MCP & Safe Text-to-SQL (`mcp_server/`, `safe_text_to_sql.py`):** Separates read-only lookups (`sqlglot` + `mcp_readonly` 3s timeout) from idempotent `disburse_claim` payouts (`idempotency_key` + append-only `payout_audit_logs`).
   - **Auth, RLS & Redis (`auth.py`, `rls.py`, `semantic_cache.py`, `rate_limiter.py`):** Enforces JWT RBAC (`403`), Postgres Row-Level Security, semantic policy caching (`>= 0.96`), and per-tenant rate limits (`429`).
   - **Next.js UI (`frontend/`):** Live SSE progress on `/submit` (`useClaimProgressStream.ts` + `DecisionCard.tsx`) and side-by-side Senior Auditor review on `/audit/[claimId]` (`409` optimistic locking).
