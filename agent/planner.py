"""
Multi-Step Planner — Phase 5.2

Forces the LLM to output a JSON array of diagnostic steps before execution,
preventing erratic tool selection in a naive ReAct loop.
"""

import json
import time

from openai import AsyncOpenAI

from agent.llm import extract_json_payload, extract_usage, get_async_llm_client
from agent.observability import DiagnosticTrace

PLANNER_SYSTEM_PROMPT = """You are a senior SRE planning an automated incident investigation.
Available tools:
- query_logs(service_name, time_window_minutes, reference_time, errors_only)
- get_system_metrics(service_name, time_window_minutes, reference_time)
- check_deploy_history(since_minutes, service_name, reference_time)
- search_runbooks(query, top_k)

Known services: checkout-service, payment-gateway, auth-service, order-service, inventory-service.
Note: The telemetry dataset spans 2026-10-12 to 2026-10-15. If the user gives a date/time, include that timestamp in your plan steps as reference_time.

Return ONLY a JSON array of 3 to 5 concise, numbered investigation steps."""


def _default_plan(diagnostic_query: str) -> list[str]:
    return [
        f"1. Query api_logs for errors and latency spikes related to: {diagnostic_query}",
        "2. Retrieve system_metrics (CPU, memory, DB connections) for the affected service",
        "3. Check deploy history around the incident window for recent config or code changes",
        f"4. Search incident runbooks for matching symptoms and remediation: {diagnostic_query}",
    ]


async def generate_plan(
    diagnostic_query: str,
    client: AsyncOpenAI | None = None,
    model: str | None = None,
    trace: DiagnosticTrace | None = None,
) -> list[str]:
    """Generate a structured diagnostic plan from a formal query."""
    if client is None or model is None:
        resolved_client, resolved_model = get_async_llm_client(model=model)
        client = client or resolved_client
        model = model or resolved_model

    started = time.perf_counter()
    response = await client.chat.completions.create(
        model=model,
        temperature=0.1,
        max_tokens=900,
        messages=[
            {"role": "system", "content": PLANNER_SYSTEM_PROMPT},
            {"role": "user", "content": diagnostic_query},
        ],
    )
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    raw = (response.choices[0].message.content or "").strip()

    steps: list[str] = []
    try:
        parsed = extract_json_payload(raw)
        if isinstance(parsed, dict) and isinstance(parsed.get("steps"), list):
            parsed = parsed["steps"]
        if isinstance(parsed, list):
            steps = [str(item).strip() for item in parsed if str(item).strip()][:6]
    except (json.JSONDecodeError, TypeError, ValueError):
        steps = []

    if not steps:
        steps = _default_plan(diagnostic_query)

    if trace is not None:
        trace.record_generation(
            name="planner",
            model=model,
            input_data={"diagnostic_query": diagnostic_query},
            output_data={"steps": steps},
            usage=extract_usage(response),
            latency_ms=elapsed_ms,
        )

    return steps
