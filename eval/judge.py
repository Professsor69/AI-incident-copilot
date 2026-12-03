"""
LLM-as-a-Judge Grader — Phase 6.2

Grades end-to-end agent diagnoses against golden ground truth and collected
tool evidence using `settings.eval_judge_model`.
Also provides deterministic fact-coverage scoring for fast sanity checks.
"""

import json
from dataclasses import dataclass
from typing import Any

from openai import AsyncOpenAI

from agent.llm import extract_json_payload, get_async_llm_client
from api.config import settings

JUDGE_SYSTEM_PROMPT = """You are an impartial SRE evaluation judge grading an AI Incident Copilot diagnosis.
Compare the agent's diagnosis against:
1. The golden expected root cause, service, deploy ID (or null if NO deploy caused it), and runbook.
2. The actual tool evidence collected during the run.

Score each dimension from 0.0 to 1.0:
- `root_cause_accuracy`: Did it pinpoint the exact root cause and deploy (or correctly identify no deploy)?
- `grounding_score`: Are all cited metrics, error codes, and deploys supported by the tool evidence (1.0 = zero hallucinations)?
- `remediation_relevance`: Are the remediation steps concrete and aligned with the expected runbook?

Return ONLY valid JSON:
{
  "root_cause_accuracy": 0.0,
  "grounding_score": 0.0,
  "remediation_relevance": 0.0,
  "overall_score": 0.0,
  "passed": false,
  "reasoning": "1-2 sentence justification."
}"""


@dataclass
class JudgeVerdict:
    """Structured LLM-as-a-Judge grading output for a single golden case."""

    case_id: str
    root_cause_accuracy: float
    grounding_score: float
    remediation_relevance: float
    overall_score: float
    passed: bool
    reasoning: str
    fact_coverage: float


def evaluate_fact_coverage(diagnosis: str, case: dict[str, Any]) -> float:
    """Compute fraction of required ground-truth facts present in the diagnosis text."""
    required = case.get("required_facts") or []
    if not required:
        return 1.0
    lowered = diagnosis.lower()
    hits = sum(1 for fact in required if str(fact).lower() in lowered)
    return round(hits / len(required), 4)


def _clamp_score(value: Any, default: float = 0.0) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return round(max(0.0, min(1.0, num)), 4)


async def judge_diagnosis(
    case: dict[str, Any],
    diagnosis: str,
    evidence: list[dict[str, Any]],
    client: AsyncOpenAI | None = None,
    model: str | None = None,
) -> JudgeVerdict:
    """Grade an agent diagnosis with LLM-as-a-Judge + deterministic fact coverage."""
    fact_cov = evaluate_fact_coverage(diagnosis, case)

    if client is None or model is None:
        resolved_client, resolved_model = get_async_llm_client(model=settings.eval_judge_model)
        client = client or resolved_client
        model = model or resolved_model

    user_prompt = json.dumps(
        {
            "case_id": case["id"],
            "query": case["query"],
            "expected_service": case.get("expected_service"),
            "expected_deploy_id": case.get("expected_deploy_id"),
            "expected_runbook": case.get("expected_runbook"),
            "expected_root_cause": case.get("expected_root_cause"),
            "agent_diagnosis": diagnosis[:4000],
            "tool_evidence_summary": evidence,
        },
        default=str,
    )[:9000]

    response = await client.chat.completions.create(
        model=model,
        temperature=0.0,
        max_tokens=700,
        messages=[
            {"role": "system", "content": JUDGE_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    )
    raw = (response.choices[0].message.content or "").strip()

    try:
        parsed = extract_json_payload(raw)
        if isinstance(parsed, dict):
            rc = _clamp_score(parsed.get("root_cause_accuracy"))
            gr = _clamp_score(parsed.get("grounding_score"))
            rem = _clamp_score(parsed.get("remediation_relevance"))
            overall = _clamp_score(
                parsed.get("overall_score"),
                default=round((rc + gr + rem) / 3.0, 4),
            )
            passed = bool(parsed.get("passed", overall >= 0.7))
            reasoning = str(parsed.get("reasoning", "")).strip() or "Graded by LLM judge."
            return JudgeVerdict(
                case_id=case["id"],
                root_cause_accuracy=rc,
                grounding_score=gr,
                remediation_relevance=rem,
                overall_score=overall,
                passed=passed,
                reasoning=reasoning,
                fact_coverage=fact_cov,
            )
    except (json.JSONDecodeError, TypeError, ValueError):
        pass

    # Fallback if judge JSON couldn't be parsed
    return JudgeVerdict(
        case_id=case["id"],
        root_cause_accuracy=fact_cov,
        grounding_score=fact_cov,
        remediation_relevance=fact_cov,
        overall_score=fact_cov,
        passed=fact_cov >= 0.7,
        reasoning="Fallback to deterministic fact coverage (unparseable judge output).",
        fact_coverage=fact_cov,
    )
