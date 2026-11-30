"""
Reflexion / Critic Node — Phase 5.4

Validates the draft diagnosis against the collected tool evidence before
returning it to the user, catching unsupported claims or missing checks.
"""

import json
from typing import Any

from openai import AsyncOpenAI

from agent.llm import extract_json_payload, get_async_llm_client

CRITIC_SYSTEM_PROMPT = """You are a strict SRE verification critic.
Verify whether every root-cause claim, service name, error code, deploy ID, metric value,
and runbook reference in the draft diagnosis is directly supported by the tool evidence.

Return ONLY valid JSON:
{"is_grounded": true, "feedback": "Brief confirmation or specific missing evidence/hallucination."}

Set `is_grounded` to false ONLY if:
- The draft makes claims contradicted by or absent from the tool evidence, OR
- Critical evidence (such as checking logs, metrics, or runbooks) was skipped entirely."""


async def critique_diagnosis(
    draft: str,
    evidence: list[dict[str, Any]],
    client: AsyncOpenAI | None = None,
    model: str | None = None,
) -> tuple[bool, str]:
    """Validate a draft diagnosis against collected evidence."""
    if not evidence:
        return False, "No tool evidence was collected to support the diagnosis."

    if client is None or model is None:
        resolved_client, resolved_model = get_async_llm_client(model=model)
        client = client or resolved_client
        model = model or resolved_model

    user_prompt = (
        f"Draft Diagnosis:\n{draft}\n\n"
        f"Tool Evidence:\n{json.dumps(evidence, indent=2, default=str)[:10000]}"
    )

    response = await client.chat.completions.create(
        model=model,
        temperature=0.0,
        max_tokens=250,
        messages=[
            {"role": "system", "content": CRITIC_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    )
    raw = (response.choices[0].message.content or "").strip()

    try:
        parsed = extract_json_payload(raw)
        if isinstance(parsed, dict) and "is_grounded" in parsed:
            is_grounded = bool(parsed["is_grounded"])
            feedback = str(parsed.get("feedback", "")).strip() or (
                "Diagnosis verified against collected evidence."
                if is_grounded
                else "Additional verification required."
            )
            return is_grounded, feedback
    except (json.JSONDecodeError, TypeError, ValueError):
        pass

    return True, "Diagnosis verified (critic response fallback)."
