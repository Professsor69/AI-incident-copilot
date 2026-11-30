"""
Tool Router & Registry — Phase 4.5

Provides:
  - `get_openai_tools()`: OpenAI function-calling schema definitions generated from Pydantic
  - `execute_tool()`: Synchronous dispatch with validation, timing, and error isolation
  - `execute_tool_async()`: Non-blocking async wrapper for FastAPI / agent loops
"""

import asyncio
import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from agent.tools.deploys import check_deploy_history
from agent.tools.runbooks import search_runbooks
from agent.tools.schemas import (
    CheckDeployHistoryInput,
    GetSystemMetricsInput,
    QueryLogsInput,
    SearchRunbooksInput,
    ToolCallResult,
)
from agent.tools.telemetry import get_system_metrics, query_logs


@dataclass(frozen=True)
class ToolSpec:
    """Metadata and callable binding for a single agent tool."""

    name: str
    description: str
    input_model: type[BaseModel]
    handler: Callable[[Any], dict]  # type: ignore[type-arg]


TOOL_REGISTRY: dict[str, ToolSpec] = {
    "query_logs": ToolSpec(
        name="query_logs",
        description=(
            "Query HTTP API logs for a microservice over a lookback window. "
            "Returns request counts, error rate, status code breakdown, latency stats, "
            "top error messages, and sample log rows."
        ),
        input_model=QueryLogsInput,
        handler=query_logs,
    ),
    "get_system_metrics": ToolSpec(
        name="get_system_metrics",
        description=(
            "Query CPU, memory, and database connection pool metrics for a microservice. "
            "Detects memory-leak trends and connection pool exhaustion."
        ),
        input_model=GetSystemMetricsInput,
        handler=get_system_metrics,
    ),
    "check_deploy_history": ToolSpec(
        name="check_deploy_history",
        description=(
            "Check recent code deployments and diff summaries across services or for a "
            "specific service within a time window."
        ),
        input_model=CheckDeployHistoryInput,
        handler=check_deploy_history,
    ),
    "search_runbooks": ToolSpec(
        name="search_runbooks",
        description=(
            "Search the SRE incident runbook knowledge base using Hybrid RAG "
            "(semantic + BM25 + cross-encoder reranking) for symptoms, triage steps, "
            "root causes, and remediation."
        ),
        input_model=SearchRunbooksInput,
        handler=search_runbooks,
    ),
}


def get_openai_tools() -> list[dict[str, Any]]:
    """Generate OpenAI Chat Completions tool definitions from Pydantic input schemas."""
    return [
        {
            "type": "function",
            "function": {
                "name": spec.name,
                "description": spec.description,
                "parameters": spec.input_model.model_json_schema(),
            },
        }
        for spec in TOOL_REGISTRY.values()
    ]


def execute_tool(
    tool_name: str,
    arguments: dict[str, Any] | str | None = None,
) -> ToolCallResult:
    """Validate arguments, invoke the requested tool, and return a standardized ToolCallResult."""
    started = time.perf_counter()

    spec = TOOL_REGISTRY.get(tool_name)
    if spec is None:
        return ToolCallResult(
            tool_name=tool_name,
            success=False,
            data={},
            error=f"Unknown tool '{tool_name}'. Available tools: {', '.join(TOOL_REGISTRY)}",
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
        )

    try:
        parsed_args: dict[str, Any]
        if arguments is None:
            parsed_args = {}
        elif isinstance(arguments, str):
            loaded = json.loads(arguments)
            if not isinstance(loaded, dict):
                raise ValueError("Tool arguments JSON must decode to an object.")
            parsed_args = loaded
        else:
            parsed_args = arguments

        validated = spec.input_model.model_validate(parsed_args)
        result_data = spec.handler(validated)
        return ToolCallResult(
            tool_name=tool_name,
            success=True,
            data=result_data,
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
        )
    except (json.JSONDecodeError, ValidationError, ValueError, FileNotFoundError) as exc:
        return ToolCallResult(
            tool_name=tool_name,
            success=False,
            data={},
            error=str(exc),
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
        )
    except Exception as exc:
        return ToolCallResult(
            tool_name=tool_name,
            success=False,
            data={},
            error=f"Unexpected tool failure ({type(exc).__name__}): {exc}",
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
        )


async def execute_tool_async(
    tool_name: str,
    arguments: dict[str, Any] | str | None = None,
) -> ToolCallResult:
    """Run `execute_tool` in a worker thread so blocking DB/ML calls do not block asyncio."""
    return await asyncio.to_thread(execute_tool, tool_name, arguments)
