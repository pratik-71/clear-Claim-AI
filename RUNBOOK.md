# ClearClaim AI — Operations Runbook

## 1. Health & Service Startup
- Start Postgres (`pgvector:pg17`), Redis (`redis:7-alpine`), FastAPI, and Next.js:
  ```bash
  docker compose up -d
  ```
- Verify backend liveness:
  ```bash
  curl http://localhost:8000/health
  ```
- Run database migrations:
  ```bash
  cd backend
  alembic upgrade head
  ```

## 2. OpenAI API Outage / Rate Limits
- **Symptom:** Claims fail extraction after 3 retries or `embedder.py` logs `RateLimitError`.
- **Action:**
  1. Check `CLAIM_EXTRACTION_PROMPT_V1` traces in Langfuse (`LANGFUSE_HOST`) to confirm whether errors are `429` or `5xx`.
  2. `embedder.py` automatically retries with exponential backoff; for sustained outages, pause new PDF ingestion jobs—existing Redis cached policy lookups (`semantic_cache.py`) continue serving repeated rules.

## 3. Replaying a Stuck or Paused LangGraph Claim
- **Symptom:** A `> $2,500` claim is paused at `hitl_gate` or needs manual replay.
- **Action:**
  1. Inspect the claim in the Senior Auditor UI: `http://localhost:3000/audit/<claim_id>` (or `GET /api/claims/<claim_id>/audit`).
  2. Resume with a Senior Auditor / Admin JWT token via `POST /api/claims/<claim_id>/resume` (`{"decision": "approved" | "denied", "auditor_id": "...", "version": 1}`).
  3. If two auditors submit simultaneously, the stale request safely returns `HTTP 409 Conflict` and `disburse_claim` guarantees pay-once idempotency.

## 4. Flushing Redis Cache After Policy Updates
- When a policy PDF is updated, `SemanticPolicyCache.bump_policy_version(tenant_id, policy_id)` automatically clears old entries and increments the version.
- For an emergency full cache flush:
  ```bash
  docker exec -it clearclaim-redis redis-cli FLUSHDB
  ```

## 5. Running Verification & Quality Gates
- Backend tests + 50-claim golden eval gate (`>= 90%`, `0` math errors):
  ```bash
  cd backend
  .venv/Scripts/python.exe -m pytest -v
  .venv/Scripts/python.exe -m evals.run_golden_eval --min-pass-rate 0.90
  ```
- Frontend checks:
  ```bash
  cd frontend
  npx tsc --noEmit && npm run lint && npm run build
  ```
