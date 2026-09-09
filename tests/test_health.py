"""
Phase 1 — API smoke tests.

Tests the /health liveness endpoint.
No mocking needed — these test pure app behaviour with no external deps.
"""

import pytest
from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)


class TestHealthEndpoint:
    """Tests for the GET /health liveness endpoint."""

    def test_health_returns_200(self) -> None:
        """Health endpoint should always return HTTP 200."""
        response = client.get("/health")
        assert response.status_code == 200

    def test_health_returns_json(self) -> None:
        """Health endpoint should return valid JSON."""
        response = client.get("/health")
        data = response.json()
        assert isinstance(data, dict)

    def test_health_status_field(self) -> None:
        """Health response must include status: ok."""
        response = client.get("/health")
        data = response.json()
        assert data["status"] == "ok"

    def test_health_env_field_present(self) -> None:
        """Health response must include the current environment."""
        response = client.get("/health")
        data = response.json()
        assert "env" in data
        assert data["env"] in ("development", "production", "staging", "test")

    def test_health_content_type(self) -> None:
        """Health endpoint should return application/json content type."""
        response = client.get("/health")
        assert "application/json" in response.headers["content-type"]


class TestAPIMetadata:
    """Tests for FastAPI app metadata (title, version, docs)."""

    def test_openapi_schema_accessible(self) -> None:
        """OpenAPI schema should be accessible at /openapi.json."""
        response = client.get("/openapi.json")
        assert response.status_code == 200

    def test_openapi_title(self) -> None:
        """OpenAPI schema should have the correct project title."""
        response = client.get("/openapi.json")
        schema = response.json()
        assert schema["info"]["title"] == "AI Incident Copilot"

    def test_openapi_version(self) -> None:
        """API version should be set correctly."""
        response = client.get("/openapi.json")
        schema = response.json()
        assert schema["info"]["version"] == "0.1.0"
