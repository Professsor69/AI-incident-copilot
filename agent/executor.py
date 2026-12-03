"""
Execution & Synthesis Node — Phase 5.3

Runs the LLM tool-calling loop across the planner's investigation steps,
executes Phase 4 tools via `execute_tool_async()`, aggregates evidence, and
synthesizes a structured, evidence-backed incident diagnosis.
"""

import json
import time
from collections.abc import Awaitable, Callable
from typing import Any, cast

from openai import AsyncOpenAI

from agent.llm import extract_usage, get_async_llm_client
from agent.observability import DiagnosticTrace
from agent.tools.router import execute_tool_async, get_openai_tools

EXECUTOR_SYSTEM_PROMPT = """You are an autonomous SRE diagnostic executor.
Follow the provided investigation plan using the available tools:
- query_logs
- get_system_metrics
- check_deploy_history
- search_runbooks

Rules:
- Always gather real evidence with tool calls before concluding.
- Pass `reference_time` (ISO-8601) set 5–10 minutes AFTER the reported incident start (e.g. if an incident started around 14:00, pass `2026-10-14T14:05:00` with `time_window_minutes=30`) so the lookback window captures both pre-incident baseline and post-onset errors. If no time is given, omit `reference_time` so tools use the latest dataset timestamp.
- Correlate logs, system metrics, deploy history, and runbook guidance.
- Once you have sufficient evidence from logs, metrics, deploys, and runbooks, stop calling tools and summarize what you found."""

SYNTHESIS_SYSTEM_PROMPT = """You are a senior SRE writing a concise, evidence-backed incident report.
Use ONLY facts observed in the provided tool evidence. Never invent metrics, timestamps, deploy IDs, or runbook IDs.
Format your response in clean Markdown with these sections:
### Root Cause
### Supporting Evidence
### Correlated Deployment
### Matched Runbook
### Recommended Remediation"""


async def _emit(
    on_event: Callable[[dict[str, Any]], Awaitable[None] | None] | None,
    event: dict[str, Any],
) -> None:
    if on_event is None:
        return
    maybe_coro = on_event(event)
    if maybe_coro is not None:
        await maybe_coro


async def execute_plan(
    plan: list[str],
    diagnostic_query: str = "",
    client: AsyncOpenAI | None = None,
    model: str | None = None,
    max_rounds: int = 8,
    on_event: Callable[[dict[str, Any]], Awaitable[None] | None] | None = None,
    feedback: str | None = None,
    prior_evidence: list[dict[str, Any]] | None = None,
    trace: DiagnosticTrace | None = None,
) -> list[dict[str, Any]]:
    """Execute a diagnostic plan via LLM tool calling and return collected evidence."""
    if client is None or model is None:
        resolved_client, resolved_model = get_async_llm_client(model=model)
        client = client or resolved_client
        model = model or resolved_model

    tools = get_openai_tools()
    evidence: list[dict[str, Any]] = list(prior_evidence or [])

    user_parts = []
    if diagnostic_query:
        user_parts.append(f"Incident Query:\n{diagnostic_query}")
    user_parts.append("Investigation Plan:\n" + "\n".join(plan))
    if prior_evidence:
        user_parts.append(
            "Already Collected Evidence:\n" + json.dumps(prior_evidence, default=str)[:4000]
        )
    if feedback:
        user_parts.append(f"Critic Feedback (gather missing evidence to address this):\n{feedback}")

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": EXECUTOR_SYSTEM_PROMPT},
        {"role": "user", "content": "\n\n".join(user_parts)},
    ]

    for round_idx in range(1, max_rounds + 1):
        started = time.perf_counter()
        response = await client.chat.completions.create(
            model=model,
            temperature=0.1,
            tools=cast(Any, tools),
            tool_choice="auto",
            messages=cast(Any, messages),
        )
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        msg = response.choices[0].message
        tool_calls: list[Any] = [tc for tc in (msg.tool_calls or []) if hasattr(tc, "function")]

        if trace is not None:
            trace.record_generation(
                name=f"executor_round_{round_idx}",
                model=model,
                input_data={"round": round_idx, "message_count": len(messages)},
                output_data={"tool_calls": [tc.function.name for tc in tool_calls]},
                usage=extract_usage(response),
                latency_ms=elapsed_ms,
            )

        if not tool_calls:
            break

        assistant_msg: dict[str, Any] = {
            "role": "assistant",
            "content": msg.content or "",
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments,
                    },
                }
                for tc in tool_calls
            ],
        }
        messages.append(assistant_msg)

        for tc in tool_calls:
            tool_name = tc.function.name
            raw_args = tc.function.arguments
            await _emit(
                on_event,
                {
                    "type": "tool_call",
                    "round": round_idx,
                    "tool": tool_name,
                    "arguments": raw_args,
                },
            )

            result = await execute_tool_async(tool_name, raw_args)
            if trace is not None:
                trace.record_tool_span(
                    tool_name=result.tool_name,
                    arguments=raw_args,
                    output_data=result.data,
                    success=result.success,
                    latency_ms=result.latency_ms,
                    error=result.error,
                )

            entry = {
                "round": round_idx,
                "tool_name": result.tool_name,
                "arguments": raw_args,
                "success": result.success,
                "latency_ms": result.latency_ms,
                "data": result.data,
                "error": result.error,
            }
            evidence.append(entry)

            await _emit(
                on_event,
                {
                    "type": "tool_result",
                    "round": round_idx,
                    "tool": result.tool_name,
                    "success": result.success,
                    "latency_ms": result.latency_ms,
                    "error": result.error,
                },
            )

            tool_payload = (
                json.dumps(result.data, default=str)
                if result.success
                else json.dumps({"error": result.error})
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": tool_payload,
                }
            )

    return evidence


async def synthesize_diagnosis(
    diagnostic_query: str,
    plan: list[str],
    evidence: list[dict[str, Any]],
    client: AsyncOpenAI | None = None,
    model: str | None = None,
    feedback: str | None = None,
    trace: DiagnosticTrace | None = None,
) -> str:
    """Synthesize a grounded Markdown diagnosis strictly from collected tool evidence."""
    if client is None or model is None:
        resolved_client, resolved_model = get_async_llm_client(model=model)
        client = client or resolved_client
        model = model or resolved_model

    prompt_parts = [
        f"Incident Query: {diagnostic_query}",
        "Plan Executed:\n" + "\n".join(plan),
        "Collected Tool Evidence:\n" + json.dumps(evidence, default=str)[:7000],
    ]
    if feedback:
        prompt_parts.append(f"Critic Feedback to Resolve:\n{feedback}")

    started = time.perf_counter()
    response = await client.chat.completions.create(
        model=model,
        temperature=0.1,
        max_tokens=2048,
        messages=[
            {"role": "system", "content": SYNTHESIS_SYSTEM_PROMPT},
            {"role": "user", "content": "\n\n".join(prompt_parts)},
        ],
    )
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    text = (response.choices[0].message.content or "").strip()

    if not text:
        summary_lines = [
            "### Root Cause",
            f"Automated investigation completed for: `{diagnostic_query}`.",
            "",
            "### Supporting Evidence",
        ]
        for item in evidence:
            status = "OK" if item.get("success") else f"ERROR: {item.get('error')}"
            summary_lines.append(
                f"- **{item.get('tool_name')}** ({status}): `{json.dumps(item.get('data'), default=str)[:300]}`"
            )
        text = "\n".join(summary_lines)

    if trace is not None:
        trace.record_generation(
            name="synthesizer",
            model=model,
            input_data={"diagnostic_query": diagnostic_query, "evidence_count": len(evidence)},
            output_data={"diagnosis_preview": text[:500]},
            usage=extract_usage(response),
            latency_ms=elapsed_ms,
        )

    return text
