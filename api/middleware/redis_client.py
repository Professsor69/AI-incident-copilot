"""
Async Redis Connection Helper — Phase 8.

Provides a shared `redis.asyncio` client with graceful fallback and automatic
periodic reconnect attempts when Redis is unavailable in local development.
"""

import logging
import time

import redis.asyncio as aioredis

from api.config import settings

logger = logging.getLogger(__name__)

_REDIS_CLIENT: aioredis.Redis | None = None
_RETRY_AFTER_MONO = 0.0
_RECONNECT_COOLDOWN_SECONDS = 30.0


async def get_redis_client() -> aioredis.Redis | None:
    """Return a connected async Redis client, or None if Redis is unreachable."""
    global _REDIS_CLIENT, _RETRY_AFTER_MONO
    if _REDIS_CLIENT is not None:
        return _REDIS_CLIENT

    now = time.monotonic()
    if now < _RETRY_AFTER_MONO:
        return None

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
        _RETRY_AFTER_MONO = 0.0
        return _REDIS_CLIENT
    except Exception as exc:
        logger.info(
            "Redis unavailable at %s (%s); using in-memory fallback (retrying in %.0fs).",
            settings.redis_url,
            exc,
            _RECONNECT_COOLDOWN_SECONDS,
        )
        _RETRY_AFTER_MONO = now + _RECONNECT_COOLDOWN_SECONDS
        return None


def reset_redis_client_cache() -> None:
    """Reset cached Redis state (primarily for tests)."""
    global _REDIS_CLIENT, _RETRY_AFTER_MONO
    _REDIS_CLIENT = None
    _RETRY_AFTER_MONO = 0.0
