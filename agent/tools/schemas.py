"""
Pydantic Tool Schemas — Phase 4.1

Strict schemas for all LLM-callable tools. The LLM uses these to understand
exactly what arguments to provide when making tool calls.
"""

from pydantic import BaseModel, Field


class QueryLogsInput(BaseModel):
    """Input schema for the query_logs tool."""

    service_name: str = Field(
        ...,
        description=(
            "Name of the service to query logs for "
            "(e.g., 'checkout-service', 'payment-gateway', 'auth-service', "
            "'order-service', 'inventory-service', or short alias like 'checkout')."
        ),
        examples=["checkout-service", "payment-gateway", "auth-service"],
    )
    time_window_minutes: int = Field(
        default=30,
        ge=1,
        le=4320,
        description="Time window in minutes to look back from reference_time (max 4320 = 72h).",
    )
    reference_time: str | None = Field(
        default=None,
        description=(
            "Optional ISO-8601 end timestamp for the lookback window "
            "(e.g., '2026-10-14T14:05:00'). Defaults to the latest log timestamp."
        ),
    )
    errors_only: bool = Field(
        default=False,
        description="If true, include only non-2xx error rows in sample logs.",
    )


class GetSystemMetricsInput(BaseModel):
    """Input schema for the get_system_metrics tool."""

    service_name: str = Field(
        ...,
        description="Name of the service to retrieve CPU, memory, and connection metrics for.",
        examples=["checkout-service", "auth-service", "order-service"],
    )
    time_window_minutes: int = Field(
        default=60,
        ge=1,
        le=4320,
        description="Time window in minutes to look back from reference_time (max 4320 = 72h).",
    )
    reference_time: str | None = Field(
        default=None,
        description=(
            "Optional ISO-8601 end timestamp for the lookback window "
            "(e.g., '2026-10-13T09:05:00'). Defaults to the latest metric timestamp."
        ),
    )


class CheckDeployHistoryInput(BaseModel):
    """Input schema for the check_deploy_history tool."""

    since_minutes: int = Field(
        default=60,
        ge=1,
        le=4320,
        description="How many minutes back from reference_time to check for deployments.",
    )
    service_name: str | None = Field(
        default=None,
        description="Optional service name filter (e.g., 'checkout-service').",
    )
    reference_time: str | None = Field(
        default=None,
        description=(
            "Optional ISO-8601 end timestamp for the deploy lookup window "
            "(e.g., '2026-10-14T14:05:00'). Defaults to the latest deploy timestamp."
        ),
    )


class SearchRunbooksInput(BaseModel):
    """Input schema for the search_runbooks tool."""

    query: str = Field(
        ...,
        description=(
            "Natural language or keyword query to search the runbook knowledge base. "
            "Include error codes, symptoms, and service names for best results."
        ),
        examples=[
            "503 errors Connection timeout pool exhausted checkout-service",
            "payment gateway 429 too many requests rate limit",
            "ERR_CIRCUIT_OPEN fast fail 503 under 10ms",
        ],
    )
    top_k: int = Field(
        default=3,
        ge=1,
        le=10,
        description="Number of top runbook chunks to return.",
    )


class ToolCallResult(BaseModel):
    """Standard result wrapper returned by all tool calls."""

    tool_name: str
    success: bool
    data: dict  # type: ignore[type-arg]
    error: str | None = None
    latency_ms: float = 0.0
