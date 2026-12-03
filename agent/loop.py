"""
Main Agentic Reasoning Loop — Phase 5 + Phase 7 Observability

Orchestrates the full Plan-and-Solve + Reflexion pipeline:
    1. Query Rewriter    (Phase 5.1)
    2. Multi-Step Planner (Phase 5.2)
    3. Execution Node    (Phase 5.3)
    4. Reflexion/Critic  (Phase 5.4)
    5. Grounded Final Diagnosis + Langfuse Trace (Phase 7)

Supports both structured SSE streaming (`stream_diagnosis_events`) and
CLI execution (`poetry run python -m agent.loop "Checkout is failing..."`).
"""

import asyncio
import sys
from collections.abc import AsyncIterator
from typing import Any

from openai import AsyncOpenAI

from agent.critic import critique_diagnosis
from agent.executor import execute_plan, synthesize_diagnosis
from agent.llm import get_async_llm_client
from agent.observability import DiagnosticTrace, start_diagnostic_trace
from agent.planner import generate_plan
from agent.rewriter import rewrite_query


async def _run_execution_streaming(
    plan: list[str],
    diagnostic_query: str,
    client: AsyncOpenAI,
    model: str,
    feedback: str | None = None,
    prior_evidence: list[dict[str, Any]] | None = None,
    trace: DiagnosticTrace | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Run `execute_plan` while yielding live tool_call/tool_result events."""
    queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

    async def _on_event(event: dict[str, Any]) -> None:
        await queue.put(event)

    async def _worker() -> list[dict[str, Any]]:
        try:
            return await execute_plan(
                plan=plan,
                diagnostic_query=diagnostic_query,
                client=client,
                model=model,
                on_event=_on_event,
                feedback=feedback,
                prior_evidence=prior_evidence,
                trace=trace,
            )
        finally:
            await queue.put(None)

    task = asyncio.create_task(_worker())
    while True:
        item = await queue.get()
        if item is None:
            break
        yield item

    evidence = await task
    yield {"type": "_evidence", "evidence": evidence}


async def stream_diagnosis_events(
    raw_query: str,
    client: AsyncOpenAI | None = None,
    model: str | None = None,
    max_critique_retries: int = 1,
) -> AsyncIterator[dict[str, Any]]:
    """Run the full agentic diagnostic pipeline, yielding structured events."""
    if not raw_query.strip():
        yield {"type": "error", "message": "Incident query cannot be empty."}
        return

    if client is None or model is None:
        try:
            resolved_client, resolved_model = get_async_llm_client(model=model)
            client = client or resolved_client
            model = model or resolved_model
        except RuntimeError as exc:
            yield {"type": "error", "message": str(exc)}
            return

    trace = start_diagnostic_trace(raw_query, model=model)

    yield {
        "type": "status",
        "stage": "rewriting",
        "message": "Rewriting incident query...",
    }
    rewritten_query = await rewrite_query(raw_query, client=client, model=model, trace=trace)
    yield {"type": "rewrite", "rewritten_query": rewritten_query}

    yield {
        "type": "status",
        "stage": "planning",
        "message": "Generating multi-step investigation plan...",
    }
    plan = await generate_plan(rewritten_query, client=client, model=model, trace=trace)
    yield {"type": "plan", "steps": plan}

    yield {
        "type": "status",
        "stage": "executing",
        "message": "Executing diagnostic tools against telemetry, deploys, and runbooks...",
    }
    evidence: list[dict[str, Any]] = []
    async for evt in _run_execution_streaming(plan, rewritten_query, client, model, trace=trace):
        if evt["type"] == "_evidence":
            evidence = evt["evidence"]
        else:
            yield evt

    diagnosis = await synthesize_diagnosis(
        diagnostic_query=rewritten_query,
        plan=plan,
        evidence=evidence,
        client=client,
        model=model,
        trace=trace,
    )
    yield {"type": "draft", "diagnosis": diagnosis}

    is_grounded = True
    feedback = ""
    for attempt in range(max_critique_retries + 1):
        yield {
            "type": "status",
            "stage": "critiquing",
            "message": f"Critic verifying evidence grounding (pass {attempt + 1})...",
        }
        is_grounded, feedback = await critique_diagnosis(
            draft=diagnosis,
            evidence=evidence,
            client=client,
            model=model,
            trace=trace,
        )
        yield {
            "type": "critique",
            "attempt": attempt + 1,
            "is_grounded": is_grounded,
            "feedback": feedback,
        }

        if is_grounded or attempt >= max_critique_retries:
            break

        yield {
            "type": "status",
            "stage": "reflexion",
            "message": f"Gathering additional evidence: {feedback}",
        }
        async for evt in _run_execution_streaming(
            plan,
            rewritten_query,
            client,
            model,
            feedback=feedback,
            prior_evidence=evidence,
            trace=trace,
        ):
            if evt["type"] == "_evidence":
                evidence = evt["evidence"]
            else:
                yield evt

        diagnosis = await synthesize_diagnosis(
            diagnostic_query=rewritten_query,
            plan=plan,
            evidence=evidence,
            client=client,
            model=model,
            feedback=feedback,
            trace=trace,
        )

    trace.finish(
        diagnosis=diagnosis,
        is_grounded=is_grounded,
        critique_feedback=feedback,
    )

    yield {
        "type": "final",
        "rewritten_query": rewritten_query,
        "plan": plan,
        "evidence": evidence,
        "is_grounded": is_grounded,
        "critique_feedback": feedback,
        "diagnosis": diagnosis,
        "telemetry": trace.summary(),
    }


async def diagnose_incident(
    raw_query: str,
    client: AsyncOpenAI | None = None,
    model: str | None = None,
) -> dict[str, Any]:
    """Run the full diagnostic pipeline and return the final structured result."""
    final_event: dict[str, Any] | None = None
    async for event in stream_diagnosis_events(raw_query, client=client, model=model):
        if event["type"] == "error":
            raise RuntimeError(event["message"])
        if event["type"] == "final":
            final_event = event

    if final_event is None:
        raise RuntimeError("Diagnostic loop ended without producing a final diagnosis.")
    return final_event


async def run_diagnostic_loop(raw_query: str) -> AsyncIterator[str]:
    """Run the diagnostic loop, yielding human-readable status lines."""
    async for event in stream_diagnosis_events(raw_query):
        etype = event["type"]
        if etype == "status":
            yield f"[{event['stage'].upper()}] {event['message']}"
        elif etype == "rewrite":
            yield f"[REWRITE] {event['rewritten_query']}"
        elif etype == "plan":
            yield "[PLAN] " + " | ".join(event["steps"])
        elif etype == "tool_call":
            yield f"[TOOL_CALL] {event['tool']}({event['arguments']})"
        elif etype == "tool_result":
            status = "OK" if event["success"] else f"ERR: {event['error']}"
            yield f"[TOOL_RESULT] {event['tool']} -> {status} ({event['latency_ms']}ms)"
        elif etype == "critique":
            yield f"[CRITIC] grounded={event['is_grounded']} — {event['feedback']}"
        elif etype == "final":
            yield f"\n{event['diagnosis']}"
        elif etype == "error":
            yield f"[ERROR] {event['message']}"


async def _cli_main(query: str) -> None:
    async for event in stream_diagnosis_events(query):
        etype = event["type"]
        if etype == "status":
            print(f"\n[{event['stage'].upper()}] {event['message']}")
        elif etype == "rewrite":
            print(f"  Rewritten: {event['rewritten_query']}")
        elif etype == "plan":
            for step in event["steps"]:
                print(f"  {step}")
        elif etype == "tool_call":
            print(f"  -> Calling {event['tool']}({event['arguments']})")
        elif etype == "tool_result":
            print(f"     <- {event['tool']} success={event['success']} ({event['latency_ms']}ms)")
        elif etype == "critique":
            print(f"  Critic: grounded={event['is_grounded']} | {event['feedback']}")
        elif etype == "final":
            print("\n" + "=" * 60)
            print(event["diagnosis"])
            print("=" * 60)
            t = event.get("telemetry", {})
            print(
                f"[TELEMETRY] trace={t.get('trace_id')} | llm_calls={t.get('llm_calls')} | "
                f"tool_calls={t.get('tool_calls')} | tokens={t.get('total_tokens')} | "
                f"total={t.get('total_duration_ms')}ms | langfuse={t.get('langfuse_enabled')}"
            )
        elif etype == "error":
            print(f"[ERROR] {event['message']}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(
            'Usage: poetry run python -m agent.loop "Checkout is failing with 503s around 2026-10-14 14:00"'
        )
        sys.exit(0)
    raw_input_query = " ".join(sys.argv[1:])
    reconfigure_fn = getattr(sys.stdout, "reconfigure", None)
    if sys.stdout.encoding != "utf-8" and callable(reconfigure_fn):
        reconfigure_fn(encoding="utf-8")
    asyncio.run(_cli_main(raw_input_query))
