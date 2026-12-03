"""
Shared Async LLM Client Factory & JSON Parsing Helpers — Phase 5.

Works uniformly with Groq (https://api.groq.com/openai/v1),
xAI Grok (https://api.x.ai/v1), OpenAI, or any OpenAI-compatible API.
"""

import json
import re
from typing import Any

from openai import AsyncOpenAI

from api.config import settings


def get_async_llm_client(
    api_key: str | None = None,
    base_url: str | None = None,
    model: str | None = None,
) -> tuple[AsyncOpenAI, str]:
    """Return a configured (AsyncOpenAI, model_name) pair or raise a clear configuration error."""
    resolved_key, resolved_base, resolved_model = settings.resolve_llm_credentials()
    final_key = api_key or resolved_key
    final_base = base_url if base_url is not None else resolved_base
    final_model = model or resolved_model

    if not final_key:
        raise RuntimeError(
            "No LLM API key configured. Paste your Groq key (GROQ_API_KEY=gsk_...) "
            "or xAI Grok key (XAI_API_KEY=xai-...) into .env and restart."
        )

    client = AsyncOpenAI(
        api_key=final_key,
        base_url=final_base,
        timeout=30.0,
        max_retries=2,
    )
    return client, final_model


def extract_json_payload(raw_text: str) -> Any:
    """Parse JSON from an LLM response, stripping optional markdown code fences."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(.*?)```", cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        cleaned = fence_match.group(1).strip()
    return json.loads(cleaned)


def extract_usage(response: Any) -> dict[str, int] | None:
    """Safely extract token usage counts from a ChatCompletion response (or mock)."""
    usage = getattr(response, "usage", None)
    if usage is None:
        return None
    prompt = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion = int(getattr(usage, "completion_tokens", 0) or 0)
    total = int(getattr(usage, "total_tokens", prompt + completion) or (prompt + completion))
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": total,
    }
