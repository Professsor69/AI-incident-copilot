"""
Telemetry Tools — Phase 4.2

Read-only SQLite investigation tools for `api_logs` and `system_metrics`.
Returns compact, aggregated summaries + representative samples so the LLM
gets high-signal evidence without blowing up the context window.
"""

import sqlite3
from collections import Counter
from collections.abc import Sequence
from datetime import datetime

from agent.tools.common import (
    compute_time_window,
    normalize_service_name,
    open_readonly_sqlite,
    parse_iso_timestamp,
)
from agent.tools.schemas import GetSystemMetricsInput, QueryLogsInput


def _resolve_table_end_time(
    conn: sqlite3.Connection,
    table: str,
    service: str,
    reference_time: str | None,
) -> datetime | None:
    """Resolve the end timestamp for a telemetry query from reference_time or table MAX."""
    if reference_time:
        return parse_iso_timestamp(reference_time)

    row = conn.execute(
        f"SELECT MAX(timestamp) AS max_ts FROM {table} WHERE service_name = ?",
        (service,),
    ).fetchone()
    if row and row["max_ts"]:
        return parse_iso_timestamp(row["max_ts"])

    fallback = conn.execute(f"SELECT MAX(timestamp) AS max_ts FROM {table}").fetchone()
    if fallback and fallback["max_ts"]:
        return parse_iso_timestamp(fallback["max_ts"])
    return None


def _percentile(sorted_values: Sequence[int | float], pct: float) -> float:
    """Compute nearest-rank percentile on a non-empty sorted list."""
    if not sorted_values:
        return 0.0
    idx = min(
        len(sorted_values) - 1,
        max(0, int((pct / 100.0) * len(sorted_values)) - 1),
    )
    return float(sorted_values[idx])


def query_logs(
    params: QueryLogsInput,
    db_path: str | None = None,
) -> dict:  # type: ignore[type-arg]
    """Query `api_logs` for a service and time window, returning aggregated error/latency stats."""
    service = normalize_service_name(params.service_name)
    conn = open_readonly_sqlite(db_path)
    try:
        end_dt = _resolve_table_end_time(conn, "api_logs", service, params.reference_time)
        if end_dt is None:
            return {
                "service_name": service,
                "total_requests": 0,
                "error_count": 0,
                "error_rate_pct": 0.0,
                "message": "No rows found in api_logs.",
            }

        start_dt, end_dt = compute_time_window(end_dt, params.time_window_minutes)
        rows = conn.execute(
            """
            SELECT timestamp, trace_id, endpoint, status_code, latency_ms, error_message
            FROM api_logs
            WHERE service_name = ?
              AND timestamp >= ?
              AND timestamp <= ?
            ORDER BY timestamp ASC
            """,
            (service, start_dt.isoformat(), end_dt.isoformat()),
        ).fetchall()

        total = len(rows)
        status_counts: Counter[str] = Counter()
        error_messages: Counter[tuple[str, str]] = Counter()
        latencies: list[int] = []
        error_rows: list[dict] = []  # type: ignore[type-arg]

        for row in rows:
            status = int(row["status_code"])
            status_counts[str(status)] += 1
            latencies.append(int(row["latency_ms"]))
            if status >= 400 or row["error_message"]:
                err_msg = row["error_message"] or f"HTTP {status}"
                error_messages[(row["endpoint"], err_msg)] += 1
                error_rows.append(
                    {
                        "timestamp": row["timestamp"],
                        "trace_id": row["trace_id"],
                        "endpoint": row["endpoint"],
                        "status_code": status,
                        "latency_ms": int(row["latency_ms"]),
                        "error_message": row["error_message"],
                    }
                )

        latencies.sort()
        error_count = len(error_rows)
        if error_rows:
            # Surface 5xx / severe errors first so baseline 4xx noise does not hide outages
            sample_source = sorted(
                error_rows,
                key=lambda r: (r["status_code"] >= 500, r["latency_ms"]),
                reverse=True,
            )
        elif not params.errors_only:
            sample_source = [
                {
                    "timestamp": r["timestamp"],
                    "trace_id": r["trace_id"],
                    "endpoint": r["endpoint"],
                    "status_code": int(r["status_code"]),
                    "latency_ms": int(r["latency_ms"]),
                    "error_message": r["error_message"],
                }
                for r in rows[:5]
            ]

        return {
            "service_name": service,
            "window_start": start_dt.isoformat(),
            "window_end": end_dt.isoformat(),
            "total_requests": total,
            "error_count": error_count,
            "error_rate_pct": round((error_count / total) * 100, 2) if total else 0.0,
            "status_code_counts": dict(status_counts),
            "latency_ms": {
                "avg": round(sum(latencies) / total, 1) if total else 0.0,
                "p95": round(_percentile(latencies, 95), 1),
                "max": latencies[-1] if latencies else 0,
            },
            "top_errors": [
                {"endpoint": endpoint, "error_message": msg, "count": count}
                for (endpoint, msg), count in error_messages.most_common(5)
            ],
            "sample_logs": sample_source[:5],
        }
    finally:
        conn.close()


def get_system_metrics(
    params: GetSystemMetricsInput,
    db_path: str | None = None,
) -> dict:  # type: ignore[type-arg]
    """Query `system_metrics` for CPU, memory, and DB connection pool utilization."""
    service = normalize_service_name(params.service_name)
    conn = open_readonly_sqlite(db_path)
    try:
        end_dt = _resolve_table_end_time(conn, "system_metrics", service, params.reference_time)
        if end_dt is None:
            return {
                "service_name": service,
                "sample_count": 0,
                "message": "No rows found in system_metrics.",
            }

        start_dt, end_dt = compute_time_window(end_dt, params.time_window_minutes)
        rows = conn.execute(
            """
            SELECT timestamp, cpu_percent, memory_mb, active_connections, max_connections
            FROM system_metrics
            WHERE service_name = ?
              AND timestamp >= ?
              AND timestamp <= ?
            ORDER BY timestamp ASC
            """,
            (service, start_dt.isoformat(), end_dt.isoformat()),
        ).fetchall()

        if not rows:
            return {
                "service_name": service,
                "window_start": start_dt.isoformat(),
                "window_end": end_dt.isoformat(),
                "sample_count": 0,
            }

        cpus = [float(r["cpu_percent"]) for r in rows]
        mems = [float(r["memory_mb"]) for r in rows]
        active_conns = [
            int(r["active_connections"]) for r in rows if r["active_connections"] is not None
        ]
        max_conns = [int(r["max_connections"]) for r in rows if r["max_connections"] is not None]

        pool_exhausted = any(
            r["active_connections"] is not None
            and r["max_connections"] is not None
            and int(r["max_connections"]) > 0
            and int(r["active_connections"]) >= int(r["max_connections"])
            for r in rows
        )

        # Detect monotonic memory climb (e.g. > 200 MB increase from start to peak)
        mem_delta = max(mems) - mems[0]
        mem_trend = (
            "climbing"
            if (len(mems) >= 3 and mem_delta >= 200.0 and mems[-1] > mems[0])
            else "stable"
        )

        # Return up to 6 representative samples (start, evenly spaced, end)
        step = max(1, len(rows) // 6)
        sampled = [dict(rows[i]) for i in range(0, len(rows), step)][:6]

        return {
            "service_name": service,
            "window_start": start_dt.isoformat(),
            "window_end": end_dt.isoformat(),
            "sample_count": len(rows),
            "cpu_percent": {
                "avg": round(sum(cpus) / len(cpus), 1),
                "max": round(max(cpus), 1),
            },
            "memory_mb": {
                "avg": round(sum(mems) / len(mems), 1),
                "min": round(min(mems), 1),
                "max": round(max(mems), 1),
                "trend": mem_trend,
            },
            "connections": {
                "active_avg": round(sum(active_conns) / len(active_conns), 1)
                if active_conns
                else None,
                "active_max": max(active_conns) if active_conns else None,
                "max_limit_min": min(max_conns) if max_conns else None,
                "max_limit_max": max(max_conns) if max_conns else None,
                "pool_exhausted": pool_exhausted,
            },
            "recent_samples": sampled,
        }
    finally:
        conn.close()
