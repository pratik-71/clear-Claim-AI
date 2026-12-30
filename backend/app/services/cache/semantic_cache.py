"""
What this file does: Semantic policy cache in Redis (`19.1`) with automatic invalidation on PDF updates (`19.2`).
Where data comes from: Policy lookup queries + embeddings scoped by `(tenant_id, policy_id, policy_version)`.
What we do: Reuses cached policy clauses when cosine similarity >= 0.96; clears/bumps version when PDFs change.
What we pass next: Returns cached `PolicyDataExtract` citations in milliseconds (never caches claim-specific math).
"""

import json
import math
from dataclasses import dataclass
from typing import Any

from app.schemas.llm_schemas.policy_extract_schema import PolicyDataExtract

DEFAULT_SIMILARITY_THRESHOLD = 0.96
DEFAULT_CACHE_TTL_SECONDS = 3600


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute exact cosine similarity between two embedding vectors."""
    if len(vec_a) != len(vec_b) or not vec_a:
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=True))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


@dataclass(frozen=True)
class CachedPolicyLookup:
    """One cached semantic policy lookup entry."""

    query_text: str
    query_embedding: list[float]
    citations: list[PolicyDataExtract]
    policy_version: int


class SemanticPolicyCache:
    """Redis-backed semantic cache scoped by `(tenant_id, policy_id, policy_version)`."""

    def __init__(
        self,
        *,
        redis_client: Any | None = None,
        similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
        ttl_seconds: int = DEFAULT_CACHE_TTL_SECONDS,
    ) -> None:
        self._redis = redis_client
        self.similarity_threshold = similarity_threshold
        self.ttl_seconds = ttl_seconds
        self._versions: dict[tuple[str, str], int] = {}
        self._memory_store: dict[tuple[str, str, int], list[CachedPolicyLookup]] = {}

    @staticmethod
    def _version_key(tenant_id: str, policy_id: str) -> str:
        return f"clearclaim:policy_version:{tenant_id}:{policy_id}"

    @staticmethod
    def _entries_key(tenant_id: str, policy_id: str, version: int) -> str:
        return f"clearclaim:semantic_cache:{tenant_id}:{policy_id}:v{version}"

    async def get_policy_version(self, *, tenant_id: str, policy_id: str) -> int:
        if self._redis is not None:
            raw = await self._redis.get(self._version_key(tenant_id, policy_id))
            return int(raw) if raw is not None else 1
        return self._versions.get((tenant_id, policy_id), 1)

    async def bump_policy_version(self, *, tenant_id: str, policy_id: str) -> int:
        """Invalidate old cached policy answers by bumping `policy_version` and clearing keys (`19.2`)."""
        current_version = await self.get_policy_version(
            tenant_id=tenant_id, policy_id=policy_id
        )
        new_version = current_version + 1
        if self._redis is not None:
            await self._redis.set(self._version_key(tenant_id, policy_id), new_version)
            await self._redis.delete(
                self._entries_key(tenant_id, policy_id, current_version)
            )
        else:
            self._versions[(tenant_id, policy_id)] = new_version
            self._memory_store.pop((tenant_id, policy_id, current_version), None)
        return new_version

    async def get_similar_citations(
        self,
        *,
        tenant_id: str,
        policy_id: str,
        query_embedding: list[float],
    ) -> list[PolicyDataExtract] | None:
        """Return cached citations if an entry in the same tenant + policy_version has similarity >= 0.96."""
        version = await self.get_policy_version(tenant_id=tenant_id, policy_id=policy_id)
        entries = await self._load_entries(
            tenant_id=tenant_id, policy_id=policy_id, version=version
        )

        best_score = -1.0
        best_citations: list[PolicyDataExtract] | None = None
        for entry in entries:
            score = cosine_similarity(query_embedding, entry.query_embedding)
            if score >= self.similarity_threshold and score > best_score:
                best_score = score
                best_citations = entry.citations
        return best_citations

    async def set_citations(
        self,
        *,
        tenant_id: str,
        policy_id: str,
        query_text: str,
        query_embedding: list[float],
        citations: list[PolicyDataExtract],
    ) -> None:
        """Cache policy citations under the current `(tenant_id, policy_id, policy_version)`."""
        version = await self.get_policy_version(tenant_id=tenant_id, policy_id=policy_id)
        new_entry = CachedPolicyLookup(
            query_text=query_text,
            query_embedding=query_embedding,
            citations=citations,
            policy_version=version,
        )
        if self._redis is not None:
            key = self._entries_key(tenant_id, policy_id, version)
            payload = json.dumps(
                {
                    "query_text": query_text,
                    "query_embedding": query_embedding,
                    "citations": [c.model_dump(mode="json") for c in citations],
                    "policy_version": version,
                }
            )
            await self._redis.rpush(key, payload)
            await self._redis.expire(key, self.ttl_seconds)
        else:
            self._memory_store.setdefault((tenant_id, policy_id, version), []).append(
                new_entry
            )

    async def _load_entries(
        self, *, tenant_id: str, policy_id: str, version: int
    ) -> list[CachedPolicyLookup]:
        if self._redis is None:
            return self._memory_store.get((tenant_id, policy_id, version), [])

        raw_items = await self._redis.lrange(
            self._entries_key(tenant_id, policy_id, version), 0, -1
        )
        entries: list[CachedPolicyLookup] = []
        for raw in raw_items:
            data = json.loads(raw)
            entries.append(
                CachedPolicyLookup(
                    query_text=str(data["query_text"]),
                    query_embedding=[float(x) for x in data["query_embedding"]],
                    citations=[
                        PolicyDataExtract.model_validate(item)
                        for item in data["citations"]
                    ],
                    policy_version=int(data["policy_version"]),
                )
            )
        return entries
