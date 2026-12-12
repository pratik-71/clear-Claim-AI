"""
What this file does: Sets safe test environment defaults before pytest imports app modules.
Where data comes from: Local test defaults (only used if real env vars are not already set).
What we do: Populates `DATABASE_URL` and `OPENAI_API_KEY` so unit tests run offline without `.env`.
What we pass next: Lets `pytest` import `app.core.config` and test payout rules without live services.
"""

import os

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/test_db")
os.environ.setdefault("OPENAI_API_KEY", "sk-test-offline-unit-tests")
