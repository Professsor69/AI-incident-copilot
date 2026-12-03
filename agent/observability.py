"""
Langfuse Observability & Local Telemetry — Phase 7.

Provides per-request trace logging, LLM generation token accounting,
tool-call latency spans, and critic grounding scores.
Gracefully falls back to local in-memory telemetry when Langfuse API keys
are not configured.
"""

import logging
import time
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

from api.config import _is_placeholder, settings

logger = logging.getLogger(__name__)

_LANGFUSE_CLIENT: Any = None
_LANGFUSE_INIT_ATTEMPTED = False


def get_langfuse_client() -> Any | None:
    """Lazily construct and cache the Langfuse client if valid keys are configured."""
    global _LANGFUSE_CLIENT, _LANGFUSE_INIT_ATTEMPTED
    if _LANGFUSE_INIT_ATTEMPTED:
        return _LANGFUSE_CLIENT

    _LANGFUSE_INIT_ATTEMPTED = True
    pub = settings.langfuse_public_key.strip()
    sec = settings.langfuse_secret_key.strip()
    if _is_placeholder(pub) or _is_placeholder(sec):
        return None

    try:
        from langfuse import Langfuse

        _LANGFUSE_CLIENT = Langfuse(
            public_key=pub,
            secret_key=sec,
            host=settings.langfuse_host,
        )
    except Exception as exc:
        logger.warning("Langfuse initialization failed; falling back to local telemetry: %s", exc)
        _LANGFUSE_CLIENT = None
    return _LANGFUSE_CLIENT


def reset_langfuse_client_cache() -> None:
    """Reset cached Langfuse client (for tests)."""
    global _LANGFUSE_CLIENT, _LANGFUSE_INIT_ATTEMPTED
    _LANGFUSE_CLIENT = None
    _LANGFUSE_INIT_ATTEMPTED = False


def is_langfuse_configured() -> bool:
    """Return True when non-placeholder Langfuse keys are configured."""
    return not _is_placeholder(settings.langfuse_public_key) and not _is_placeholder(
        settings.langfuse_secret_key
    )


@dataclass
class DiagnosticTrace:
    """Per-request observability trace tracking LLM generations and tool spans."""

    query: str
    model: str
    trace_id: str = field(default_factory=lambda: uuid4().hex[:16])
    started_at: float = field(default_factory=time.perf_counter)
    langfuse_client: Any | None = None
    _lf_trace: Any | None = field(default=None, repr=False)
    llm_calls: int = 0
    tool_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    tool_latency_ms: float = 0.0
    llm_latency_ms: float = 0.0

    def __post_init__(self) -> None:
        if self.langfuse_client is not None:
            try:
                self._lf_trace = self.langfuse_client.trace(
                    id=self.trace_id,
                    name="incident-diagnosis",
                    input={"query": self.query},
                    metadata={"model": self.model, "env": settings.app_env},
                )
            except Exception as exc:
                logger.warning("Failed to create Langfuse trace: %s", exc)
                self._lf_trace = None

    def record_generation(
        self,
        name: str,
        model: str,
        input_data: Any,
        output_data: Any,
        usage: dict[str, int] | None = None,
        latency_ms: float = 0.0,
    ) -> None:
        """Record an LLM generation call and accumulate token usage."""
        self.llm_calls += 1
        self.llm_latency_ms += latency_ms
        if usage:
            self.prompt_tokens += int(usage.get("prompt_tokens", 0))
            self.completion_tokens += int(usage.get("completion_tokens", 0))
            self.total_tokens += int(usage.get("total_tokens", 0))

        if self._lf_trace is not None:
            try:
                lf_usage = (
                    {
                        "input": usage.get("prompt_tokens", 0),
                        "output": usage.get("completion_tokens", 0),
                        "total": usage.get("total_tokens", 0),
                    }
                    if usage
                    else None
                )
                self._lf_trace.generation(
                    name=name,
                    model=model,
                    input=input_data,
                    output=output_data,
                    usage=lf_usage,
                    metadata={"latency_ms": round(latency_ms, 2)},
                )
            except Exception as exc:
                logger.warning("Failed to record Langfuse generation '%s': %s", name, exc)

    def record_tool_span(
        self,
        tool_name: str,
        arguments: Any,
        output_data: Any,
        success: bool,
        latency_ms: float,
        error: str | None = None,
    ) -> None:
        """Record a Phase 4 tool execution span."""
        self.tool_calls += 1
        self.tool_latency_ms += latency_ms

        if self._lf_trace is not None:
            try:
                self._lf_trace.span(
                    name=f"tool:{tool_name}",
                    input=arguments,
                    output=output_data if success else {"error": error},
                    level="DEFAULT" if success else "ERROR",
                    status_message=error,
                    metadata={"latency_ms": round(latency_ms, 2), "success": success},
                )
            except Exception as exc:
                logger.warning("Failed to record Langfuse tool span '%s': %s", tool_name, exc)

    def finish(
        self,
        diagnosis: str,
        is_grounded: bool,
        critique_feedback: str,
    ) -> None:
        """Finalize trace output, log critic grounding score, and flush Langfuse."""
        if self._lf_trace is not None:
            try:
                self._lf_trace.update(output={"diagnosis": diagnosis, "telemetry": self.summary()})
                self._lf_trace.score(
                    name="critic_grounded",
                    value=1.0 if is_grounded else 0.0,
                    comment=critique_feedback,
                )
                if self.langfuse_client is not None:
                    self.langfuse_client.flush()
            except Exception as exc:
                logger.warning("Failed to finalize Langfuse trace: %s", exc)

    def summary(self) -> dict[str, Any]:
        """Return compact telemetry metrics for API/SSE responses."""
        elapsed_ms = (time.perf_counter() - self.started_at) * 1000.0
        return {
            "trace_id": self.trace_id,
            "langfuse_enabled": self._lf_trace is not None,
            "model": self.model,
            "total_duration_ms": round(elapsed_ms, 1),
            "llm_calls": self.llm_calls,
            "tool_calls": self.tool_calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "llm_latency_ms": round(self.llm_latency_ms, 1),
            "tool_latency_ms": round(self.tool_latency_ms, 1),
        }


def start_diagnostic_trace(
    query: str,
    model: str,
    langfuse_client: Any | None = None,
) -> DiagnosticTrace:
    """Create a DiagnosticTrace backed by Langfuse if configured (or local-only)."""
    client = langfuse_client if langfuse_client is not None else get_langfuse_client()
    return DiagnosticTrace(query=query, model=model, langfuse_client=client)
