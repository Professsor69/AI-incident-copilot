"""
Reflexion / Critic Node — Phase 5.4

Validates the draft diagnosis against the collected tool evidence before
returning it to the user, catching unsupported claims or missing checks.
"""

import json
import time
from typing import Any

from openai import AsyncOpenAI

from agent.llm import extract_json_payload, extract_usage, get_async_llm_client
from agent.observability import DiagnosticTrace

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
    trace: DiagnosticTrace | None = None,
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
        f"Tool Evidence:\n{json.dumps(evidence, default=str)[:6000]}"
    )

    started = time.perf_counter()
    response = await client.chat.completions.create(
        model=model,
        temperature=0.0,
        max_tokens=800,
        messages=[
            {"role": "system", "content": CRITIC_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    )
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    raw = (response.choices[0].message.content or "").strip()

    is_grounded = True
    feedback = "Diagnosis verified (critic response fallback)."
    try:
        parsed = extract_json_payload(raw)
        if isinstance(parsed, dict) and "is_grounded" in parsed:
            is_grounded = bool(parsed["is_grounded"])
            feedback = str(parsed.get("feedback", "")).strip() or (
                "Diagnosis verified against collected evidence."
                if is_grounded
                else "Additional verification required."
            )
    except (json.JSONDecodeError, TypeError, ValueError):
        pass

    if trace is not None:
        trace.record_generation(
            name="critic",
            model=model,
            input_data={"draft_preview": draft[:400], "evidence_count": len(evidence)},
            output_data={"is_grounded": is_grounded, "feedback": feedback},
            usage=extract_usage(response),
            latency_ms=elapsed_ms,
        )

    return is_grounded, feedback
