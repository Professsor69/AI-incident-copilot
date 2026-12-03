"""
Unit tests for Phase 8 Redis Cache, Sliding-Window Rate Limiter,
and /api/v1/diagnose middleware integration.
"""

from unittest.mock import AsyncMock

import fakeredis.aioredis
import pytest
from fastapi.testclient import TestClient

from api.main import app
from api.middleware.cache import ResponseCache, build_cache_key, normalize_cache_query
from api.middleware.rate_limit import SlidingWindowRateLimiter
from api.routes import diagnose as diagnose_route

client = TestClient(app)


class TestResponseCache:
    """Tests ResponseCache with FakeRedis and in-memory fallback."""

    def test_query_normalization_and_key_consistency(self) -> None:
        assert normalize_cache_query("  Checkout   503 ") == "checkout 503"
        assert build_cache_key("Checkout 503") == build_cache_key("  checkout   503\n")

    async def test_fakeredis_cache_hit_and_miss(self) -> None:
        fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
        cache = ResponseCache(ttl_seconds=300, redis_client=fake_redis)

        assert await cache.get("Checkout 503") is None
        await cache.set("Checkout 503", {"diagnosis": "Pool exhausted"})

        hit = await cache.get("  checkout   503 ")
        assert hit is not None
        assert hit["diagnosis"] == "Pool exhausted"
        await fake_redis.aclose()

    async def test_in_memory_fallback_when_redis_unavailable(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "api.middleware.cache.get_redis_client",
            AsyncMock(return_value=None),
        )
        cache = ResponseCache(ttl_seconds=60)
        await cache.set("TLS expired", {"diagnosis": "RB-008"})
        hit = await cache.get("tls expired")
        assert hit == {"diagnosis": "RB-008"}


class TestSlidingWindowRateLimiter:
    """Tests per-client rate limiting with FakeRedis and in-memory fallback."""

    async def test_fakeredis_enforces_limit(self) -> None:
        fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
        limiter = SlidingWindowRateLimiter(
            max_requests=2,
            window_seconds=60,
            redis_client=fake_redis,
        )

        ok1, rem1, _ = await limiter.check("10.0.0.1")
        ok2, rem2, _ = await limiter.check("10.0.0.1")
        ok3, rem3, retry3 = await limiter.check("10.0.0.1")

        assert (ok1, rem1) == (True, 1)
        assert (ok2, rem2) == (True, 0)
        assert ok3 is False
        assert rem3 == 0
        assert retry3 >= 1
        await fake_redis.aclose()

    async def test_in_memory_fallback_enforces_limit(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            "api.middleware.rate_limit.get_redis_client",
            AsyncMock(return_value=None),
        )
        limiter = SlidingWindowRateLimiter(max_requests=1, window_seconds=60)
        ok1, _, _ = await limiter.check("127.0.0.1")
        ok2, _, retry2 = await limiter.check("127.0.0.1")

        assert ok1 is True
        assert ok2 is False
        assert retry2 >= 1


class TestDiagnoseMiddlewareIntegration:
    """Tests /api/v1/diagnose caching and 429 rate-limit responses."""

    def test_diagnose_uses_cache_on_repeat_query(self, monkeypatch: pytest.MonkeyPatch) -> None:
        fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
        monkeypatch.setattr(
            diagnose_route,
            "response_cache",
            ResponseCache(ttl_seconds=300, redis_client=fake_redis),
        )
        monkeypatch.setattr(
            diagnose_route,
            "rate_limiter",
            SlidingWindowRateLimiter(max_requests=10, window_seconds=60, redis_client=fake_redis),
        )
        mock_diagnose = AsyncMock(
            return_value={
                "type": "final",
                "diagnosis": "Pool exhausted",
                "is_grounded": True,
            }
        )
        monkeypatch.setattr(diagnose_route, "diagnose_incident", mock_diagnose)

        first = client.post(
            "/api/v1/diagnose",
            json={"query": "Checkout 503", "stream": False},
        )
        second = client.post(
            "/api/v1/diagnose",
            json={"query": "  checkout   503 ", "stream": False},
        )

        assert first.status_code == 200
        assert first.json()["cached"] is False
        assert second.status_code == 200
        assert second.json()["cached"] is True
        assert mock_diagnose.await_count == 1

    def test_diagnose_returns_429_when_rate_limited(self, monkeypatch: pytest.MonkeyPatch) -> None:
        fake_redis = fakeredis.aioredis.FakeRedis(decode_responses=True)
        monkeypatch.setattr(
            diagnose_route,
            "response_cache",
            ResponseCache(ttl_seconds=300, redis_client=fake_redis),
        )
        monkeypatch.setattr(
            diagnose_route,
            "rate_limiter",
            SlidingWindowRateLimiter(max_requests=1, window_seconds=60, redis_client=fake_redis),
        )
        monkeypatch.setattr(
            diagnose_route,
            "diagnose_incident",
            AsyncMock(return_value={"type": "final", "diagnosis": "OK"}),
        )

        res1 = client.post("/api/v1/diagnose", json={"query": "query 1", "stream": False})
        res2 = client.post("/api/v1/diagnose", json={"query": "query 2", "stream": False})

        assert res1.status_code == 200
        assert res2.status_code == 429
        assert "Retry-After" in res2.headers
