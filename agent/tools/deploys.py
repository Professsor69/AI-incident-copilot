"""
Deploy History Tool — Phase 4.3

Queries `data/mock_deploys.json` (simulated GitHub PR/deployment API)
for deployments within a lookback window, optionally filtered by service.
"""

import json
from pathlib import Path

from agent.tools.common import (
    compute_time_window,
    normalize_service_name,
    parse_iso_timestamp,
)
from agent.tools.schemas import CheckDeployHistoryInput

DEFAULT_DEPLOYS_PATH = "data/mock_deploys.json"


def check_deploy_history(
    params: CheckDeployHistoryInput,
    deploys_path: str = DEFAULT_DEPLOYS_PATH,
) -> dict:  # type: ignore[type-arg]
    """Return deployments that occurred within `since_minutes` before `reference_time`."""
    path = Path(deploys_path)
    if not path.exists():
        raise FileNotFoundError(f"Deploy history file not found at '{path}'.")

    with path.open(encoding="utf-8") as f:
        all_deploys: list[dict] = json.load(f)  # type: ignore[type-arg]

    if not all_deploys:
        return {
            "deploy_count": 0,
            "deploys": [],
        }

    parsed_items = [(parse_iso_timestamp(item["timestamp"]), item) for item in all_deploys]
    end_dt = (
        parse_iso_timestamp(params.reference_time)
        if params.reference_time
        else max(ts for ts, _ in parsed_items)
    )
    start_dt, end_dt = compute_time_window(end_dt, params.since_minutes)

    service_filter = normalize_service_name(params.service_name) if params.service_name else None

    matching = [
        item
        for ts, item in parsed_items
        if start_dt <= ts <= end_dt
        and (
            service_filter is None or normalize_service_name(item["service_name"]) == service_filter
        )
    ]
    matching.sort(key=lambda item: parse_iso_timestamp(item["timestamp"]), reverse=True)

    return {
        "window_start": start_dt.isoformat(),
        "window_end": end_dt.isoformat(),
        "service_filter": service_filter,
        "deploy_count": len(matching),
        "deploys": matching,
    }
