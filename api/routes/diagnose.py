"""
Diagnosis & Runbooks Routes — /api/v1/diagnose, /api/v1/runbooks

Exposes both real-time Server-Sent Events (SSE) streaming and standard JSON
responses for the Phase 5 agentic diagnostic loop, protected by Phase 8
sliding-window rate limiting and response caching.
"""

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from agent.loop import diagnose_incident, stream_diagnosis_events
from api.middleware.cache import ResponseCache
from api.middleware.rate_limit import SlidingWindowRateLimiter

router = APIRouter(tags=["diagnosis"])

response_cache = ResponseCache()
rate_limiter = SlidingWindowRateLimiter()
RUNBOOKS_DIR = Path("data/runbooks")


class DiagnoseRequest(BaseModel):
    """Request body for incident diagnosis."""

    query: str = Field(
        ...,
        min_length=3,
        max_length=1000,
        description="Natural-language incident description (include timestamps if known).",
        examples=["Checkout is returning 503 errors around 2026-10-14 14:00"],
    )
    stream: bool = Field(
        default=True,
        description="Stream live reasoning events via SSE (true) or return a single JSON payload (false).",
    )
    use_cache: bool = Field(
        default=True,
        description="Return cached diagnosis if an identical query was answered within TTL.",
    )


def _client_identifier(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


async def _replay_cached_sse(cached: dict[str, Any]) -> AsyncIterator[dict[str, str]]:
    """Replay a cached diagnosis rapidly as standard SSE frames."""
    status_evt = {
        "type": "status",
        "stage": "cache",
        "message": "Cache hit — returning recent grounded diagnosis.",
    }
    yield {"event": "status", "data": json.dumps(status_evt)}

    if cached.get("rewritten_query"):
        yield {
            "event": "rewrite",
            "data": json.dumps({"type": "rewrite", "rewritten_query": cached["rewritten_query"]}),
        }
    if cached.get("plan"):
        yield {
            "event": "plan",
            "data": json.dumps({"type": "plan", "steps": cached["plan"]}),
        }
    yield {
        "event": "critique",
        "data": json.dumps(
            {
                "type": "critique",
                "attempt": 1,
                "is_grounded": cached.get("is_grounded", True),
                "feedback": cached.get("critique_feedback", "Served from response cache."),
            }
        ),
    }
    final_payload = {**cached, "type": "final", "cached": True}
    yield {"event": "final", "data": json.dumps(final_payload, default=str)}


async def _sse_event_stream(query: str, use_cache: bool) -> AsyncIterator[dict[str, str]]:
    """Convert structured diagnostic events into SSE payloads and cache final results."""
    if use_cache:
        cached = await response_cache.get(query)
        if cached is not None:
            async for frame in _replay_cached_sse(cached):
                yield frame
            return

    try:
        async for event in stream_diagnosis_events(query):
            if event.get("type") == "final" and use_cache:
                await response_cache.set(query, event)
            yield {
                "event": str(event.get("type", "message")),
                "data": json.dumps(event, default=str),
            }
    except Exception as exc:
        yield {
            "event": "error",
            "data": json.dumps({"type": "error", "message": str(exc)}),
        }


@router.post("/diagnose", response_model=None)
async def diagnose(
    body: DiagnoseRequest,
    request: Request,
) -> EventSourceResponse | dict[str, Any]:
    """Run autonomous incident diagnosis over telemetry logs, metrics, deploys, and runbooks."""
    client_id = _client_identifier(request)
    allowed, _remaining, retry_after = await rate_limiter.check(client_id)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded. Retry in {retry_after}s.",
            headers={"Retry-After": str(retry_after)},
        )

    if body.stream:
        return EventSourceResponse(_sse_event_stream(body.query, use_cache=body.use_cache))

    if body.use_cache:
        cached = await response_cache.get(body.query)
        if cached is not None:
            return {**cached, "cached": True}

    try:
        result = await diagnose_incident(body.query)
        if body.use_cache:
            await response_cache.set(body.query, result)
        return {**result, "cached": False}
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/runbooks")
async def list_runbooks() -> dict[str, Any]:
    """Return metadata for all Markdown runbooks indexed in the knowledge base."""
    if not RUNBOOKS_DIR.exists():
        return {"count": 0, "runbooks": []}

    items: list[dict[str, str]] = []
    for path in sorted(RUNBOOKS_DIR.glob("*.md")):
        lines = [
            line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()
        ]
        title_line = next(
            (line.lstrip("# ").strip() for line in lines if line.startswith("# ")), path.stem
        )
        rb_id = path.name.split("-", 2)[:2]
        code = "-".join(rb_id) if len(rb_id) == 2 else path.stem
        trigger = next((line.lstrip("- ").strip() for line in lines if line.startswith("- ")), "")
        items.append(
            {
                "id": code,
                "filename": path.name,
                "title": title_line,
                "primary_signal": trigger,
            }
        )

    return {"count": len(items), "runbooks": items}
