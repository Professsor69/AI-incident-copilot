"""
Sliding-Window Rate Limiter — Phase 8.2

Limits `/api/v1/diagnose` requests per client IP using Redis sorted sets
(`ZREMRANGEBYSCORE` + `ZADD` + `ZCARD`) with an in-memory deque fallback.
"""

import time
from collections import defaultdict, deque
from typing import Any
from uuid import uuid4

from api.config import settings
from api.middleware.redis_client import get_redis_client


class SlidingWindowRateLimiter:
    """Per-client sliding-window rate limiter."""

    def __init__(
        self,
        max_requests: int | None = None,
        window_seconds: int | None = None,
        redis_client: Any | None = None,
    ) -> None:
        self.max_requests = (
            max_requests if max_requests is not None else settings.rate_limit_requests
        )
        self.window_seconds = (
            window_seconds if window_seconds is not None else settings.rate_limit_window_seconds
        )
        self._explicit_redis = redis_client
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    async def _client(self) -> Any | None:
        if self._explicit_redis is not None:
            return self._explicit_redis
        return await get_redis_client()

    async def check(self, identifier: str) -> tuple[bool, int, int]:
        """
        Check and record a request for `identifier`.

        Returns:
            (allowed, remaining_requests, retry_after_seconds)
        """
        now = time.time()
        window_start = now - self.window_seconds
        redis_key = f"ratelimit:v1:{identifier}"

        client = await self._client()
        if client is not None:
            try:
                await client.zremrangebyscore(redis_key, "-inf", window_start)
                count = int(await client.zcard(redis_key))
                if count >= self.max_requests:
                    oldest = await client.zrange(redis_key, 0, 0, withscores=True)
                    retry_after = (
                        max(1, int(self.window_seconds - (now - float(oldest[0][1]))))
                        if oldest
                        else self.window_seconds
                    )
                    return False, 0, retry_after

                member = f"{now}:{uuid4().hex[:8]}"
                await client.zadd(redis_key, {member: now})
                await client.expire(redis_key, self.window_seconds + 1)
                remaining = max(0, self.max_requests - (count + 1))
                return True, remaining, 0
            except Exception:
                pass

        # In-memory sliding window fallback
        bucket = self._buckets[identifier]
        while bucket and bucket[0] <= window_start:
            bucket.popleft()

        if len(bucket) >= self.max_requests:
            retry_after = max(1, int(self.window_seconds - (now - bucket[0])))
            return False, 0, retry_after

        bucket.append(now)
        remaining = max(0, self.max_requests - len(bucket))
        return True, remaining, 0
