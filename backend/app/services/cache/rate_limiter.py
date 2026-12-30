"""
What this file does: Enforces per-tenant request and AI token rate limits in Redis (`19.3`).
Where data comes from: `AuthenticatedUser.tenant_id` on incoming API calls.
What we do: Counts requests/min and tokens/hour per tenant and raises HTTP 429 if a tenant exceeds its budget.
What we pass next: Protects shared OpenAI quotas so one tenant spike never slows down other tenants.
"""

import time
from typing import Any

from fastapi import HTTPException, status

DEFAULT_MAX_REQUESTS_PER_MINUTE = 60
DEFAULT_MAX_TOKENS_PER_HOUR = 100_000


class TenantRateLimitExceededError(HTTPException):
    """Raised with HTTP 429 when a tenant exceeds its request or token budget."""

    def __init__(self, detail: str) -> None:
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=detail,
        )


class TenantRateLimiter:
    """Tracks requests/min and AI tokens/hour per `tenant_id` (Redis or in-memory)."""

    def __init__(
        self,
        *,
        redis_client: Any | None = None,
        max_requests_per_minute: int = DEFAULT_MAX_REQUESTS_PER_MINUTE,
        max_tokens_per_hour: int = DEFAULT_MAX_TOKENS_PER_HOUR,
    ) -> None:
        self._redis = redis_client
        self.max_requests_per_minute = max_requests_per_minute
        self.max_tokens_per_hour = max_tokens_per_hour
        self._request_counts: dict[tuple[str, int], int] = {}
        self._token_counts: dict[tuple[str, int], int] = {}

    async def check_and_consume(
        self,
        *,
        tenant_id: str,
        estimated_tokens: int = 0,
    ) -> None:
        """Increment tenant counters and raise HTTP 429 if request or token quota is exceeded."""
        now_sec = int(time.time())
        minute_bucket = now_sec // 60
        hour_bucket = now_sec // 3600

        req_count = await self._increment_counter(
            redis_key=f"clearclaim:rl:req:{tenant_id}:{minute_bucket}",
            memory_store=self._request_counts,
            memory_key=(tenant_id, minute_bucket),
            amount=1,
            ttl_seconds=60,
        )
        if req_count > self.max_requests_per_minute:
            raise TenantRateLimitExceededError(
                f"Tenant '{tenant_id}' exceeded {self.max_requests_per_minute} requests/minute."
            )

        if estimated_tokens > 0:
            token_count = await self._increment_counter(
                redis_key=f"clearclaim:rl:tok:{tenant_id}:{hour_bucket}",
                memory_store=self._token_counts,
                memory_key=(tenant_id, hour_bucket),
                amount=estimated_tokens,
                ttl_seconds=3600,
            )
            if token_count > self.max_tokens_per_hour:
                raise TenantRateLimitExceededError(
                    f"Tenant '{tenant_id}' exceeded {self.max_tokens_per_hour} tokens/hour."
                )

    async def _increment_counter(
        self,
        *,
        redis_key: str,
        memory_store: dict[tuple[str, int], int],
        memory_key: tuple[str, int],
        amount: int,
        ttl_seconds: int,
    ) -> int:
        if self._redis is not None:
            new_val = int(await self._redis.incrby(redis_key, amount))
            if new_val == amount:
                await self._redis.expire(redis_key, ttl_seconds)
            return new_val

        updated = memory_store.get(memory_key, 0) + amount
        memory_store[memory_key] = updated
        return updated
