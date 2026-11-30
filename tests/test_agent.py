"""
Unit tests for Phase 5 Agentic Reasoning Loop and Provider Config.

Uses mocked AsyncOpenAI responses to exercise rewriting, planning,
tool-calling execution, synthesis, critic reflexion, and Groq/xAI Grok
credential resolution offline.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from agent.critic import critique_diagnosis
from agent.executor import execute_plan, synthesize_diagnosis
from agent.llm import extract_json_payload
from agent.loop import diagnose_incident, stream_diagnosis_events
from agent.planner import generate_plan
from agent.rewriter import rewrite_query
from api.config import GROQ_BASE_URL, XAI_BASE_URL, Settings


def _msg(content: str | None = None, tool_calls: list | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=tool_calls or []))
        ]
    )


def _tool_call(call_id: str, name: str, arguments: str) -> SimpleNamespace:
    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=arguments),
    )


class TestProviderResolution:
    """Tests auto-detection of Groq, xAI Grok, and OpenAI credentials."""

    def test_detects_groq_key(self) -> None:
        s = Settings(_env_file=None, groq_api_key="gsk_test_123", agent_llm_model="gpt-4o-mini")
        key, base_url, model = s.resolve_llm_credentials()
        assert key == "gsk_test_123"
        assert base_url == GROQ_BASE_URL
        assert model == "llama-3.3-70b-versatile"

    def test_detects_xai_grok_key(self) -> None:
        s = Settings(
            _env_file=None, xai_api_key="xai-test-123", agent_llm_model="llama-3.3-70b-versatile"
        )
        key, base_url, model = s.resolve_llm_credentials()
        assert key == "xai-test-123"
        assert base_url == XAI_BASE_URL
        assert model == "grok-3-mini"

    def test_ignores_placeholders(self) -> None:
        s = Settings(_env_file=None, groq_api_key="your_groq_api_key_here", openai_api_key="")
        key, _, _ = s.resolve_llm_credentials()
        assert key == ""


class TestJsonExtraction:
    """Tests JSON extraction from fenced/raw LLM outputs."""

    def test_strips_markdown_code_fence(self) -> None:
        payload = extract_json_payload('```json\n["1. Step one", "2. Step two"]\n```')
        assert payload == ["1. Step one", "2. Step two"]


class TestAgentNodes:
    """Tests individual Phase 5 nodes with mocked AsyncOpenAI client."""

    async def test_rewrite_query(self) -> None:
        client = MagicMock()
        client.chat.completions.create = AsyncMock(
            return_value=_msg("Investigate 503 errors on checkout-service at 2026-10-14T14:00:00.")
        )
        out = await rewrite_query("checkout slow at 14:00", client=client, model="test-model")
        assert "checkout-service" in out

    async def test_generate_plan_parses_json_and_falls_back(self) -> None:
        client = MagicMock()
        client.chat.completions.create = AsyncMock(
            return_value=_msg('```json\n["1. Check logs", "2. Check deploys"]\n```')
        )
        steps = await generate_plan("checkout 503", client=client, model="test-model")
        assert steps == ["1. Check logs", "2. Check deploys"]

        client.chat.completions.create = AsyncMock(return_value=_msg("not valid json"))
        fallback = await generate_plan("checkout 503", client=client, model="test-model")
        assert len(fallback) == 4

    async def test_execute_plan_dispatches_tool_calls(self) -> None:
        client = MagicMock()
        client.chat.completions.create = AsyncMock(
            side_effect=[
                _msg(
                    tool_calls=[
                        _tool_call(
                            "tc_1",
                            "check_deploy_history",
                            '{"since_minutes": 30, "service_name": "checkout", "reference_time": "2026-10-14T14:05:00"}',
                        )
                    ]
                ),
                _msg("Done gathering evidence."),
            ]
        )

        evidence = await execute_plan(
            ["1. Check deploy history"],
            diagnostic_query="Checkout 503",
            client=client,
            model="test-model",
        )
        assert len(evidence) == 1
        assert evidence[0]["tool_name"] == "check_deploy_history"
        assert evidence[0]["success"] is True
        assert evidence[0]["data"]["deploys"][0]["deploy_id"] == "dep-8f7a9c"

    async def test_critique_diagnosis_rejects_empty_evidence(self) -> None:
        grounded, feedback = await critique_diagnosis("Draft", [])
        assert grounded is False
        assert "No tool evidence" in feedback


class TestFullDiagnosticLoop:
    """Tests end-to-end loop including critic reflexion retry."""

    async def test_loop_runs_reflexion_pass_when_critic_rejects_first_draft(self) -> None:
        client = MagicMock()
        client.chat.completions.create = AsyncMock(
            side_effect=[
                # 1. rewrite_query
                _msg("Investigate checkout-service 503 around 2026-10-14T14:00:00."),
                # 2. generate_plan
                _msg('["1. Check deploy history"]'),
                # 3. execute_plan (round 1 tool call, round 2 stop)
                _msg(
                    tool_calls=[
                        _tool_call(
                            "tc_1",
                            "check_deploy_history",
                            '{"since_minutes": 30, "service_name": "checkout", "reference_time": "2026-10-14T14:05:00"}',
                        )
                    ]
                ),
                _msg("Initial checks complete."),
                # 4. synthesize_diagnosis (draft 1)
                _msg("### Root Cause\nSuspected pool issue."),
                # 5. critique_diagnosis (reject -> trigger reflexion)
                _msg('{"is_grounded": false, "feedback": "Verify deploy details explicitly."}'),
                # 6. reflexion execute_plan (stop immediately)
                _msg("Confirmed."),
                # 7. synthesize_diagnosis (final draft)
                _msg("### Root Cause\nDeploy dep-8f7a9c reduced max_connections from 100 to 30."),
                # 8. critique_diagnosis (approve)
                _msg('{"is_grounded": true, "feedback": "All claims grounded in tool evidence."}'),
            ]
        )

        result = await diagnose_incident(
            "Checkout 503 at 2026-10-14 14:00",
            client=client,
            model="test-model",
        )
        assert result["is_grounded"] is True
        assert "dep-8f7a9c" in result["diagnosis"]
        assert len(result["evidence"]) == 1

    async def test_stream_emits_error_when_no_api_key_configured(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "agent.loop.get_async_llm_client",
            MagicMock(side_effect=RuntimeError("No LLM API key configured.")),
        )
        events = [evt async for evt in stream_diagnosis_events("Checkout is slow")]
        assert events[-1]["type"] == "error"
        assert "No LLM API key" in events[-1]["message"]

    async def test_synthesize_diagnosis_returns_text(self) -> None:
        client = MagicMock()
        client.chat.completions.create = AsyncMock(return_value=_msg("### Root Cause\nConfirmed."))
        out = await synthesize_diagnosis(
            "Checkout 503",
            ["1. Check logs"],
            [{"tool_name": "query_logs", "success": True, "data": {"error_count": 10}}],
            client=client,
            model="test-model",
        )
        assert "Confirmed" in out
