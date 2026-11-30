"""
Query Rewriter — Phase 5.1

Rewrites vague user queries into formal diagnostic queries before
passing them to the agent planning stage.
"""

from openai import AsyncOpenAI

from agent.llm import get_async_llm_client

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
) -> str:
    """Rewrite a vague incident description into a structured diagnostic query."""
    cleaned = raw_query.strip()
    if not cleaned:
        raise ValueError("Incident query cannot be empty.")

    if client is None or model is None:
        resolved_client, resolved_model = get_async_llm_client(model=model)
        client = client or resolved_client
        model = model or resolved_model

    response = await client.chat.completions.create(
        model=model,
        temperature=0.1,
        max_tokens=200,
        messages=[
            {"role": "system", "content": REWRITER_SYSTEM_PROMPT},
            {"role": "user", "content": cleaned},
        ],
    )
    rewritten = (response.choices[0].message.content or "").strip()
    return rewritten or cleaned
