"""
AI Incident Copilot — Agent tools.

Pydantic-validated tool schemas, tool implementations, and the tool router.
"""

from agent.tools.deploys import check_deploy_history
from agent.tools.router import (
    TOOL_REGISTRY,
    execute_tool,
    execute_tool_async,
    get_openai_tools,
)
from agent.tools.runbooks import search_runbooks
from agent.tools.schemas import (
    CheckDeployHistoryInput,
    GetSystemMetricsInput,
    QueryLogsInput,
    SearchRunbooksInput,
    ToolCallResult,
)
from agent.tools.telemetry import get_system_metrics, query_logs

__all__ = [
    "CheckDeployHistoryInput",
    "GetSystemMetricsInput",
    "QueryLogsInput",
    "SearchRunbooksInput",
    "TOOL_REGISTRY",
    "ToolCallResult",
    "check_deploy_history",
    "execute_tool",
    "execute_tool_async",
    "get_openai_tools",
    "get_system_metrics",
    "query_logs",
    "search_runbooks",
]
