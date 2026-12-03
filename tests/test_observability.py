"""
Unit tests for Phase 7 Langfuse Observability & Telemetry.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from agent.loop import diagnose_incident
from agent.observability import (
    DiagnosticTrace,
    is_langfuse_configured,
    start_diagnostic_trace,
)


class TestObservabilityConfig:
    """Tests Langfuse key detection and placeholder filtering."""

    def test_placeholder_keys_do_not_enable_langfuse(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            "agent.observability.settings.langfuse_public_key", "your_langfuse_public_key_here"
        )
        monkeypatch.setattr(
            "agent.observability.settings.langfuse_secret_key", "your_langfuse_secret_key_here"
        )
        assert is_langfuse_configured() is False

    def test_real_keys_enable_langfuse(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("agent.observability.settings.langfuse_public_key", "pk-lf-123")
        monkeypatch.setattr("agent.observability.settings.langfuse_secret_key", "sk-lf-456")
        assert is_langfuse_configured() is True


class TestDiagnosticTrace:
    """Tests local token/latency accounting and Langfuse SDK calls."""

    def test_local_only_trace_accumulates_metrics(self) -> None:
        trace = DiagnosticTrace(query="checkout 503", model="openai/gpt-oss-120b")
        trace.record_generation(
            name="rewriter",
            model="openai/gpt-oss-120b",
            input_data={"q": "checkout 503"},
            output_data={"out": "formal"},
            usage={"prompt_tokens": 100, "completion_tokens": 25, "total_tokens": 125},
            latency_ms=42.5,
        )
        trace.record_tool_span(
            tool_name="query_logs",
            arguments={"service_name": "checkout"},
            output_data={"error_count": 120},
            success=True,
            latency_ms=9.3,
        )
        trace.finish(diagnosis="Root cause", is_grounded=True, critique_feedback="OK")

        summary = trace.summary()
        assert summary["langfuse_enabled"] is False
        assert summary["llm_calls"] == 1
        assert summary["tool_calls"] == 1
        assert summary["total_tokens"] == 125
        assert summary["tool_latency_ms"] == 9.3

    def test_langfuse_trace_logs_generations_spans_and_score(self) -> None:
        fake_lf_trace = MagicMock()
        fake_lf = MagicMock()
        fake_lf.trace.return_value = fake_lf_trace

        trace = start_diagnostic_trace(
            query="checkout 503",
            model="openai/gpt-oss-120b",
            langfuse_client=fake_lf,
        )
        trace.record_generation(
            name="planner",
            model="openai/gpt-oss-120b",
            input_data="q",
            output_data=["1. step"],
            usage={"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70},
            latency_ms=10.0,
        )
        trace.record_tool_span(
            tool_name="query_logs",
            arguments="{}",
            output_data={},
            success=False,
            latency_ms=3.0,
            error="db missing",
        )
        trace.finish(diagnosis="Done", is_grounded=True, critique_feedback="Verified")

        assert trace.summary()["langfuse_enabled"] is True
        fake_lf_trace.generation.assert_called_once()
        fake_lf_trace.span.assert_called_once()
        fake_lf_trace.score.assert_called_once_with(
            name="critic_grounded",
            value=1.0,
            comment="Verified",
        )
        fake_lf.flush.assert_called_once()


class TestLoopTelemetryOutput:
    """Verifies final event includes Phase 7 telemetry summary."""

    async def test_diagnose_incident_includes_telemetry(self) -> None:
        def _resp(
            content: str | None,
            tokens: int = 10,
            tool_calls: list | None = None,
        ) -> SimpleNamespace:
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content=content, tool_calls=tool_calls or [])
                    )
                ],
                usage=SimpleNamespace(
                    prompt_tokens=tokens, completion_tokens=5, total_tokens=tokens + 5
                ),
            )

        tc = SimpleNamespace(
            id="tc_1",
            function=SimpleNamespace(
                name="check_deploy_history",
                arguments='{"since_minutes": 30, "service_name": "checkout", "reference_time": "2026-10-14T14:05:00"}',
            ),
        )

        client = MagicMock()
        client.chat.completions.create = AsyncMock(
            side_effect=[
                _resp("Rewritten query"),
                _resp('["1. Check deploy history"]'),
                _resp(None, tool_calls=[tc]),
                _resp("Tool calls complete."),
                _resp("### Root Cause\nDeploy dep-8f7a9c."),
                _resp('{"is_grounded": true, "feedback": "OK"}'),
            ]
        )

        result = await diagnose_incident("Checkout slow", client=client, model="test-model")
        assert "telemetry" in result
        assert result["telemetry"]["llm_calls"] == 6
        assert result["telemetry"]["tool_calls"] == 1
        assert result["telemetry"]["total_tokens"] == 90
