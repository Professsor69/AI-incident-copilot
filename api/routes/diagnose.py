"""
Diagnosis Route — POST /api/v1/diagnose

Exposes both real-time Server-Sent Events (SSE) streaming and standard JSON
responses for the Phase 5 agentic diagnostic loop.
"""

import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from agent.loop import diagnose_incident, stream_diagnosis_events

router = APIRouter(tags=["diagnosis"])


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


async def _sse_event_stream(query: str) -> AsyncIterator[dict[str, str]]:
    """Convert structured diagnostic events into SSE payloads."""
    try:
        async for event in stream_diagnosis_events(query):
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
async def diagnose(request: DiagnoseRequest) -> EventSourceResponse | dict[str, Any]:
    """Run autonomous incident diagnosis over telemetry logs, metrics, deploys, and runbooks."""
    if request.stream:
        return EventSourceResponse(_sse_event_stream(request.query))

    try:
        return await diagnose_incident(request.query)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
