"""
Async Redis Connection Helper — Phase 8.

Provides a shared `redis.asyncio` client with graceful fallback when
Redis is unavailable in local development.
"""

import logging

import redis.asyncio as aioredis

from api.config import settings

logger = logging.getLogger(__name__)

_REDIS_CLIENT: aioredis.Redis | None = None
_REDIS_UNAVAILABLE = False


async def get_redis_client() -> aioredis.Redis | None:
    """Return a connected async Redis client, or None if Redis is unreachable."""
    global _REDIS_CLIENT, _REDIS_UNAVAILABLE
    if _REDIS_UNAVAILABLE:
        return None

    if _REDIS_CLIENT is not None:
        return _REDIS_CLIENT

    try:
        client = aioredis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=0.5,
            socket_timeout=0.5,
        )
        await client.ping()  # type: ignore[misc]
        _REDIS_CLIENT = client
        return _REDIS_CLIENT
    except Exception as exc:
        logger.info(
            "Redis unavailable at %s (%s); using in-memory fallback.", settings.redis_url, exc
        )
        _REDIS_UNAVAILABLE = True
        return None


def reset_redis_client_cache() -> None:
    """Reset cached Redis state (primarily for tests)."""
    global _REDIS_CLIENT, _REDIS_UNAVAILABLE
    _REDIS_CLIENT = None
    _REDIS_UNAVAILABLE = False
