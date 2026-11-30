"""
Shared helper utilities for Phase 4 agent tools.

Handles service alias normalization, UTC/naive ISO timestamp parsing,
time-window resolution, and read-only SQLite connections.
"""

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from api.config import settings

SERVICE_ALIASES: dict[str, str] = {
    "checkout": "checkout-service",
    "checkout-service": "checkout-service",
    "payment": "payment-gateway",
    "payments": "payment-gateway",
    "payment-gateway": "payment-gateway",
    "stripe": "payment-gateway",
    "auth": "auth-service",
    "auth-service": "auth-service",
    "order": "order-service",
    "orders": "order-service",
    "order-service": "order-service",
    "inventory": "inventory-service",
    "catalog": "inventory-service",
    "inventory-service": "inventory-service",
}


def normalize_service_name(service_name: str) -> str:
    """Normalize short service names/aliases into canonical service identifiers."""
    cleaned = service_name.strip().lower()
    return SERVICE_ALIASES.get(cleaned, cleaned)


def parse_iso_timestamp(value: str) -> datetime:
    """Parse an ISO-8601 string into a naive UTC datetime for uniform SQLite/JSON comparison."""
    normalized = value.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is not None:
        dt = dt.astimezone(UTC).replace(tzinfo=None)
    return dt


def open_readonly_sqlite(db_path: str | None = None) -> sqlite3.Connection:
    """Open a read-only SQLite connection with row-dict factory."""
    path = Path(db_path or settings.sqlite_db_path)
    if not path.exists():
        raise FileNotFoundError(
            f"SQLite database not found at '{path}'. Run `poetry run python scripts/seed_db.py`."
        )
    conn = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def compute_time_window(
    end_dt: datetime,
    window_minutes: int,
) -> tuple[datetime, datetime]:
    """Return (start_dt, end_dt) given an inclusive end timestamp and lookback minutes."""
    start_dt = end_dt - timedelta(minutes=window_minutes)
    return start_dt, end_dt
