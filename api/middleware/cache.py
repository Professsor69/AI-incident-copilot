"""
Response Cache — Phase 8.1

Caches final incident diagnosis payloads in Redis (or in-memory fallback)
keyed by normalized query hash with a configurable TTL (`CACHE_TTL_SECONDS`).
"""

import hashlib
import json
import re
import time
from typing import Any

from api.config import settings
from api.middleware.redis_client import get_redis_client


def normalize_cache_query(query: str) -> str:
    """Normalize incident query text so minor whitespace/case diffs hit the same cache entry."""
    return re.sub(r"\s+", " ", query.strip().lower())


def build_cache_key(query: str) -> str:
    """Return deterministic cache key for a normalized incident query."""
    digest = hashlib.sha256(normalize_cache_query(query).encode("utf-8")).hexdigest()[:24]
    return f"diag:v1:{digest}"


class ResponseCache:
    """Async response cache backed by Redis with automatic in-memory TTL fallback."""

    def __init__(
        self,
        ttl_seconds: int | None = None,
        redis_client: Any | None = None,
    ) -> None:
        self.ttl_seconds = ttl_seconds if ttl_seconds is not None else settings.cache_ttl_seconds
        self._explicit_redis = redis_client
        self._memory: dict[str, tuple[float, str]] = {}

    async def _client(self) -> Any | None:
        if self._explicit_redis is not None:
            return self._explicit_redis
        return await get_redis_client()

    async def get(self, query: str) -> dict[str, Any] | None:
        """Fetch cached diagnosis payload for `query`, or None on miss/expiry."""
        if self.ttl_seconds <= 0:
            return None

        key = build_cache_key(query)
        client = await self._client()
        if client is not None:
            try:
                raw = await client.get(key)
                if raw:
                    data: dict[str, Any] = json.loads(raw)
                    return data
                return None
            except Exception:
                pass

        entry = self._memory.get(key)
        if entry is None:
            return None
        expires_at, raw = entry
        if time.monotonic() >= expires_at:
            self._memory.pop(key, None)
            return None
        parsed: dict[str, Any] = json.loads(raw)
        return parsed

    async def set(self, query: str, payload: dict[str, Any]) -> None:
        """Store diagnosis payload under normalized `query` key with TTL."""
        if self.ttl_seconds <= 0:
            return

        key = build_cache_key(query)
        serialized = json.dumps(payload, default=str)
        client = await self._client()
        if client is not None:
            try:
                await client.set(key, serialized, ex=self.ttl_seconds)
                return
            except Exception:
                pass

        self._memory[key] = (time.monotonic() + self.ttl_seconds, serialized)
