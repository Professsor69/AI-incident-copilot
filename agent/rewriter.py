"""
Query Rewriter — Phase 5.1

Rewrites vague user queries into formal diagnostic queries before
passing them to the agent planning stage.
"""

import time

from openai import AsyncOpenAI

from agent.llm import extract_usage, get_async_llm_client
from agent.observability import DiagnosticTrace

REWRITER_SYSTEM_PROMPT = """You are an SRE incident triage assistant.
Rewrite the user's raw incident report into a concise, formal diagnostic query.
Rules:
- Preserve any mentioned service names, endpoints, error codes, status codes, and timestamps verbatim.
- Expand vague symptoms into concrete investigation angles (API logs, latency/error rates, CPU/memory/connection metrics, recent deployments, and matching runbooks).
- Output ONLY the rewritten query text (1-3 sentences, no preamble or markdown)."""


async def rewrite_query(
    raw_query: str,
    client: AsyncOpenAI | None = None,
    model: str | None = None,
    trace: DiagnosticTrace | None = None,
) -> str:
    """Rewrite a vague incident description into a structured diagnostic query."""
    cleaned = raw_query.strip()
    if not cleaned:
        raise ValueError("Incident query cannot be empty.")

    if client is None or model is None:
        resolved_client, resolved_model = get_async_llm_client(model=model)
        client = client or resolved_client
        model = model or resolved_model

    started = time.perf_counter()
    response = await client.chat.completions.create(
        model=model,
        temperature=0.1,
        max_tokens=512,
        messages=[
            {"role": "system", "content": REWRITER_SYSTEM_PROMPT},
            {"role": "user", "content": cleaned},
        ],
    )
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    rewritten = (response.choices[0].message.content or "").strip() or cleaned

    if trace is not None:
        trace.record_generation(
            name="query_rewriter",
            model=model,
            input_data={"raw_query": cleaned},
            output_data={"rewritten_query": rewritten},
            usage=extract_usage(response),
            latency_ms=elapsed_ms,
        )

    return rewritten
