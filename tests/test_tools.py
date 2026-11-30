"""
Unit tests for Phase 4 Agent Tools and Tool Router.

Uses temporary SQLite databases and JSON files so all tests run
deterministically in CI without requiring pre-seeded gitignored artifacts.
"""

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

from agent.tools.common import normalize_service_name, parse_iso_timestamp
from agent.tools.deploys import check_deploy_history
from agent.tools.router import execute_tool, execute_tool_async, get_openai_tools
from agent.tools.runbooks import search_runbooks
from agent.tools.schemas import (
    CheckDeployHistoryInput,
    GetSystemMetricsInput,
    QueryLogsInput,
    SearchRunbooksInput,
)
from agent.tools.telemetry import get_system_metrics, query_logs


def _create_temp_db(tmp_path: Path) -> str:
    """Create and populate a small deterministic SQLite telemetry DB."""
    db_file = tmp_path / "test_incident.sqlite"
    schema_sql = Path("data/schema.sql").read_text(encoding="utf-8")
    conn = sqlite3.connect(db_file)
    conn.executescript(schema_sql)

    conn.executemany(
        "INSERT INTO api_logs "
        "(timestamp, trace_id, service_name, endpoint, status_code, latency_ms, error_message) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            ("2026-10-14T13:55:00", "t1", "checkout-service", "/checkout", 200, 40, None),
            (
                "2026-10-14T14:00:00",
                "t2",
                "checkout-service",
                "/checkout",
                503,
                6200,
                "Connection timeout: pool exhausted",
            ),
            (
                "2026-10-14T14:01:00",
                "t3",
                "checkout-service",
                "/checkout",
                503,
                7400,
                "Connection timeout: pool exhausted",
            ),
            ("2026-10-14T14:02:00", "t4", "payment-gateway", "/charge", 200, 90, None),
        ],
    )
    conn.executemany(
        "INSERT INTO system_metrics "
        "(timestamp, service_name, cpu_percent, memory_mb, active_connections, max_connections) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        [
            ("2026-10-14T14:00:00", "checkout-service", 65.0, 512.0, 30, 30),
            ("2026-10-14T14:01:00", "checkout-service", 68.0, 515.0, 30, 30),
            ("2026-10-13T08:30:00", "auth-service", 40.0, 380.0, 15, 100),
            ("2026-10-13T08:45:00", "auth-service", 55.0, 650.0, 18, 100),
            ("2026-10-13T09:00:00", "auth-service", 72.0, 940.0, 20, 100),
        ],
    )
    conn.commit()
    conn.close()
    return str(db_file)


class TestToolHelpers:
    """Tests for service alias normalization and timestamp parsing."""

    def test_service_alias_normalization(self) -> None:
        assert normalize_service_name("checkout") == "checkout-service"
        assert normalize_service_name("PAYMENT") == "payment-gateway"
        assert normalize_service_name("auth-service") == "auth-service"
        assert normalize_service_name("custom-svc") == "custom-svc"

    def test_parse_iso_timestamp_normalizes_utc_z(self) -> None:
        dt = parse_iso_timestamp("2026-10-14T13:50:00Z")
        assert dt == datetime(2026, 10, 14, 13, 50, 0)
        assert dt.tzinfo is None


class TestTelemetryTools:
    """Tests for query_logs and get_system_metrics."""

    def test_query_logs_aggregates_errors_and_latencies(self, tmp_path: Path) -> None:
        db_path = _create_temp_db(tmp_path)
        result = query_logs(
            QueryLogsInput(
                service_name="checkout",
                time_window_minutes=15,
                reference_time="2026-10-14T14:05:00",
            ),
            db_path=db_path,
        )

        assert result["service_name"] == "checkout-service"
        assert result["total_requests"] == 3
        assert result["error_count"] == 2
        assert result["error_rate_pct"] == 66.67
        assert result["status_code_counts"] == {"200": 1, "503": 2}
        assert result["latency_ms"]["max"] == 7400
        assert result["top_errors"][0]["error_message"] == "Connection timeout: pool exhausted"

    def test_get_system_metrics_detects_pool_exhaustion(self, tmp_path: Path) -> None:
        db_path = _create_temp_db(tmp_path)
        result = get_system_metrics(
            GetSystemMetricsInput(
                service_name="checkout",
                time_window_minutes=15,
                reference_time="2026-10-14T14:05:00",
            ),
            db_path=db_path,
        )

        assert result["sample_count"] == 2
        assert result["connections"]["pool_exhausted"] is True
        assert result["connections"]["active_max"] == 30
        assert result["connections"]["max_limit_min"] == 30

    def test_get_system_metrics_detects_memory_climb(self, tmp_path: Path) -> None:
        db_path = _create_temp_db(tmp_path)
        result = get_system_metrics(
            GetSystemMetricsInput(
                service_name="auth",
                time_window_minutes=45,
                reference_time="2026-10-13T09:05:00",
            ),
            db_path=db_path,
        )

        assert result["sample_count"] == 3
        assert result["memory_mb"]["trend"] == "climbing"
        assert result["connections"]["pool_exhausted"] is False


class TestDeployHistoryTool:
    """Tests for check_deploy_history."""

    def test_filters_by_window_and_service_alias(self, tmp_path: Path) -> None:
        deploys_file = tmp_path / "deploys.json"
        deploys_file.write_text(
            json.dumps(
                [
                    {
                        "deploy_id": "dep-1",
                        "timestamp": "2026-10-14T13:50:00Z",
                        "service_name": "checkout-service",
                        "author": "alice",
                        "commit_message": "lower pool",
                        "diff_summary": "- 100\n+ 30",
                    },
                    {
                        "deploy_id": "dep-2",
                        "timestamp": "2026-10-12T17:55:00Z",
                        "service_name": "payment-gateway",
                        "author": "bob",
                        "commit_message": "retries",
                        "diff_summary": "- 1\n+ 5",
                    },
                ]
            ),
            encoding="utf-8",
        )

        hit = check_deploy_history(
            CheckDeployHistoryInput(
                since_minutes=30,
                service_name="checkout",
                reference_time="2026-10-14T14:05:00",
            ),
            deploys_path=str(deploys_file),
        )
        assert hit["deploy_count"] == 1
        assert hit["deploys"][0]["deploy_id"] == "dep-1"

        empty = check_deploy_history(
            CheckDeployHistoryInput(
                since_minutes=60,
                reference_time="2026-10-14T03:05:00",
            ),
            deploys_path=str(deploys_file),
        )
        assert empty["deploy_count"] == 0


class TestSearchRunbooksTool:
    """Tests for search_runbooks wrapper."""

    def test_formats_pipeline_results(self) -> None:
        fake_pipeline = MagicMock()
        fake_pipeline.search_runbooks.return_value = [
            {
                "id": "RB-001-1",
                "source": "RB-001-db-connection-exhaustion.md",
                "rerank_score": 7.942123,
                "text": "## Trigger / Symptoms\n503 errors",
            }
        ]

        res = search_runbooks(
            SearchRunbooksInput(query="503 pool exhausted", top_k=2),
            pipeline=fake_pipeline,
        )
        assert res["result_count"] == 1
        assert res["results"][0]["rerank_score"] == 7.9421
        fake_pipeline.search_runbooks.assert_called_once_with("503 pool exhausted", final_top_k=2)


class TestToolRouter:
    """Tests for OpenAI tool definitions and router validation/dispatch."""

    def test_openai_tool_schemas_registered(self) -> None:
        tools = get_openai_tools()
        names = [t["function"]["name"] for t in tools]
        assert names == [
            "query_logs",
            "get_system_metrics",
            "check_deploy_history",
            "search_runbooks",
        ]

    def test_execute_tool_handles_unknown_and_invalid_args(self) -> None:
        unknown = execute_tool("nonexistent_tool", {})
        assert unknown.success is False
        assert "Unknown tool" in (unknown.error or "")

        bad_json = execute_tool("query_logs", "{bad json")
        assert bad_json.success is False

        bad_schema = execute_tool("query_logs", {"time_window_minutes": 999999})
        assert bad_schema.success is False

    def test_execute_tool_accepts_json_string(self) -> None:
        res = execute_tool(
            "check_deploy_history",
            json.dumps({"since_minutes": 300, "reference_time": "2026-10-14T14:05:00"}),
        )
        assert res.success is True
        assert res.data["deploy_count"] == 2
        assert res.data["deploys"][0]["deploy_id"] == "dep-8f7a9c"

    async def test_execute_tool_async(self) -> None:
        res = await execute_tool_async(
            "check_deploy_history",
            {
                "since_minutes": 30,
                "service_name": "checkout",
                "reference_time": "2026-10-14T14:05:00",
            },
        )
        assert res.success is True
        assert res.data["deploys"][0]["deploy_id"] == "dep-8f7a9c"
