"""
API tests for the prototype UI and POST /api/v1/diagnose endpoint.
"""

import json
from collections.abc import AsyncIterator
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from api.main import app
from api.middleware.cache import ResponseCache
from api.middleware.rate_limit import SlidingWindowRateLimiter
from api.routes import diagnose as diagnose_route

client = TestClient(app)


@pytest.fixture(autouse=True)
def _reset_route_middleware(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(diagnose_route, "response_cache", ResponseCache(ttl_seconds=0))
    monkeypatch.setattr(
        diagnose_route,
        "rate_limiter",
        SlidingWindowRateLimiter(max_requests=100, window_seconds=60),
    )


class TestPrototypeUI:
    """Tests for the interactive GET / prototype UI."""

    def test_root_serves_html_ui(self) -> None:
        res = client.get("/")
        assert res.status_code == 200
        assert "AI Incident Copilot" in res.text
        assert "/api/v1/diagnose" in res.text


class TestDiagnoseEndpoint:
    """Tests for POST /api/v1/diagnose in JSON and SSE modes."""

    def test_non_streaming_diagnose_returns_json(self, monkeypatch: pytest.MonkeyPatch) -> None:
        mock_result = {
            "type": "final",
            "rewritten_query": "Check checkout-service 503 errors.",
            "plan": ["1. query_logs"],
            "evidence": [],
            "is_grounded": True,
            "critique_feedback": "Grounded.",
            "diagnosis": "### Root Cause\nDB pool exhausted by dep-8f7a9c.",
        }
        monkeypatch.setattr(
            "api.routes.diagnose.diagnose_incident",
            AsyncMock(return_value=mock_result),
        )

        res = client.post(
            "/api/v1/diagnose",
            json={"query": "Checkout is returning 503s", "stream": False},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["is_grounded"] is True
        assert "dep-8f7a9c" in body["diagnosis"]

    def test_non_streaming_returns_503_when_api_key_missing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "api.routes.diagnose.diagnose_incident",
            AsyncMock(side_effect=RuntimeError("No LLM API key configured.")),
        )

        res = client.post(
            "/api/v1/diagnose",
            json={"query": "Checkout is returning 503s", "stream": False},
        )
        assert res.status_code == 503
        assert "No LLM API key" in res.json()["detail"]

    def test_streaming_diagnose_emits_sse_events(self, monkeypatch: pytest.MonkeyPatch) -> None:
        async def fake_stream(_query: str) -> AsyncIterator[dict[str, Any]]:
            yield {"type": "status", "stage": "rewriting", "message": "Rewriting..."}
            yield {"type": "final", "diagnosis": "Done"}

        monkeypatch.setattr("api.routes.diagnose.stream_diagnosis_events", fake_stream)

        res = client.post(
            "/api/v1/diagnose",
            json={"query": "Checkout is returning 503s", "stream": True},
        )
        assert res.status_code == 200
        assert "text/event-stream" in res.headers["content-type"]
        assert "event: status" in res.text
        assert "event: final" in res.text
        assert json.dumps({"type": "final", "diagnosis": "Done"}) in res.text


class TestRunbooksEndpoint:
    """Tests for GET /api/v1/runbooks metadata listing."""

    def test_lists_all_20_runbooks(self) -> None:
        res = client.get("/api/v1/runbooks")
        assert res.status_code == 200
        body = res.json()
        assert body["count"] == 20
        assert len(body["runbooks"]) == 20
        assert body["runbooks"][0]["id"] == "RB-001"
