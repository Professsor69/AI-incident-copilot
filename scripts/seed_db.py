"""
Data Seeding Engine — Phase 2.

Generates 3 days of deterministic, reproducible observability data:
  - 3 days of healthy baseline traffic (95% 200s, 20-150ms latency)
  - RB-001 incident: DB connection pool exhaustion at 2026-10-14 14:00
    (10 mins after dep-8f7a9c which lowered max_connections from 100 → 30)
  - RB-002 incident: Payment API rate limiting at 2026-10-12 18:00
    (5 mins after dep-2b4f1e which increased retries from 1 → 5)

Usage:
    poetry run python scripts/seed_db.py
"""

import sqlite3
import random
import os
import sys
from datetime import datetime, timedelta

# Force UTF-8 output on Windows (avoids cp1252 UnicodeEncodeError with checkmarks)
if sys.stdout.encoding != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]

DB_PATH = "data/incident_db.sqlite"
SCHEMA_PATH = "data/schema.sql"


def setup_db() -> sqlite3.Connection:
    """Initializes the database using the schema file."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    with open(SCHEMA_PATH) as f:
        conn.executescript(f.read())
    return conn


def generate_healthy_traffic(
    conn: sqlite3.Connection, start_time: datetime, end_time: datetime
) -> None:
    """Generates baseline, healthy logs and metrics for all services."""
    cursor = conn.cursor()
    current_time = start_time

    logs = []
    metrics = []

    while current_time < end_time:
        # Healthy API Log — one request every 10 seconds per service
        for service, endpoint in [
            ("checkout-service", "/checkout"),
            ("checkout-service", "/cart"),
            ("payment-gateway", "/charge"),
        ]:
            logs.append((
                current_time.isoformat(),
                f"trace-{random.randint(10000, 99999)}",
                service,
                endpoint,
                200 if random.random() > 0.05 else 400,  # 95% success rate
                random.randint(20, 150),  # 20–150ms latency
                None,
            ))

        # Healthy system metrics — one sample per minute
        if current_time.second == 0:
            for service in ["checkout-service", "payment-gateway"]:
                metrics.append((
                    current_time.isoformat(),
                    service,
                    random.uniform(20.0, 45.0),    # Normal CPU: 20–45%
                    random.uniform(200.0, 512.0),  # Normal Memory: 200–512MB
                    random.randint(10, 25),         # Active connections (healthy)
                    100,                            # Max connections (healthy pool)
                ))

        current_time += timedelta(seconds=10)

    cursor.executemany(
        "INSERT INTO api_logs "
        "(timestamp, trace_id, service_name, endpoint, status_code, latency_ms, error_message) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        logs,
    )
    cursor.executemany(
        "INSERT INTO system_metrics "
        "(timestamp, service_name, cpu_percent, memory_mb, active_connections, max_connections) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        metrics,
    )
    conn.commit()
    print(f"  ✓ Healthy traffic: {len(logs)} log rows, {len(metrics)} metric rows")


def inject_db_exhaustion(conn: sqlite3.Connection) -> None:
    """
    Injects RB-001 incident: DB connection pool exhaustion.

    Timeline:
      2026-10-14 13:50 — dep-8f7a9c deployed (max_connections: 100 → 30)
      2026-10-14 14:00 — Incident starts (connection pool starved)
    """
    cursor = conn.cursor()
    incident_start = datetime(2026, 10, 14, 14, 0, 0)

    logs = []
    metrics = []

    for i in range(120):  # 2 minutes of chaos (120 seconds)
        current = incident_start + timedelta(seconds=i)

        # 503 errors with massive latency — classic pool exhaustion signature
        logs.append((
            current.isoformat(),
            f"trace-err-checkout-{i}",
            "checkout-service",
            "/checkout",
            503,
            random.randint(5000, 9000),  # 5–9s latency (connection wait timeout)
            "Connection timeout: pool exhausted",
        ))

        # Metrics: pool maxed out at 30/30 (matching the bad deploy diff)
        if i % 10 == 0:
            metrics.append((
                current.isoformat(),
                "checkout-service",
                65.0,   # CPU elevated (threads blocked waiting for connections)
                512.0,  # Memory at ceiling
                30,     # active_connections == max_connections (pool full)
                30,     # max_connections dropped from 100 → 30 by dep-8f7a9c
            ))

    cursor.executemany(
        "INSERT INTO api_logs "
        "(timestamp, trace_id, service_name, endpoint, status_code, latency_ms, error_message) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        logs,
    )
    cursor.executemany(
        "INSERT INTO system_metrics "
        "(timestamp, service_name, cpu_percent, memory_mb, active_connections, max_connections) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        metrics,
    )
    conn.commit()
    print(f"  ✓ RB-001 incident injected: {len(logs)} error logs, {len(metrics)} metric samples")


def inject_rate_limiting(conn: sqlite3.Connection) -> None:
    """
    Injects RB-002 incident: Third-party payment API rate limiting.

    Timeline:
      2026-10-12 17:55 — dep-2b4f1e deployed (retries: 1 → 5)
      2026-10-12 18:00 — Stripe starts rate limiting our IPs (429/504)
    """
    cursor = conn.cursor()
    incident_start = datetime(2026, 10, 12, 18, 0, 0)

    logs = []
    metrics = []

    for i in range(180):  # 3 minutes of cascading retries
        current = incident_start + timedelta(seconds=i)

        # Alternating 429s and 504s — hallmark of rate limiting + retry storm
        status = 429 if i % 3 != 0 else 504
        error = (
            "429 Too Many Requests: Stripe rate limit exceeded"
            if status == 429
            else "504 Gateway Timeout: upstream connection refused"
        )

        logs.append((
            current.isoformat(),
            f"trace-err-payment-{i}",
            "payment-gateway",
            "/charge",
            status,
            random.randint(2000, 8000),
            error,
        ))

        # Metrics stay normal — this is an EXTERNAL block, not internal exhaustion
        # This is the key diagnostic signal for RB-002 vs RB-001
        if i % 10 == 0:
            metrics.append((
                current.isoformat(),
                "payment-gateway",
                random.uniform(20.0, 35.0),   # Normal CPU (not a resource issue)
                random.uniform(200.0, 400.0), # Normal memory
                random.randint(5, 15),         # Normal connections
                100,                           # Max connections unchanged
            ))

    cursor.executemany(
        "INSERT INTO api_logs "
        "(timestamp, trace_id, service_name, endpoint, status_code, latency_ms, error_message) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        logs,
    )
    cursor.executemany(
        "INSERT INTO system_metrics "
        "(timestamp, service_name, cpu_percent, memory_mb, active_connections, max_connections) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        metrics,
    )
    conn.commit()
    print(f"  * RB-002 incident injected: {len(logs)} error logs, {len(metrics)} metric samples")


def main() -> None:
    print("[START] Seeding deterministic observability database...")
    random.seed(42)  # Ensures reproducible data across runs

    conn = setup_db()
    print(f"  * Schema initialised at {DB_PATH}")

    # 3-day window: 2026-10-12 00:00 → 2026-10-15 00:00
    start_time = datetime(2026, 10, 12, 0, 0, 0)
    end_time = datetime(2026, 10, 15, 0, 0, 0)

    print("\n[DATA] Generating healthy baseline traffic (3 days)...")
    generate_healthy_traffic(conn, start_time, end_time)

    print("\n[INCIDENT-1] Injecting RB-001: DB connection pool exhaustion...")
    inject_db_exhaustion(conn)

    print("\n[INCIDENT-2] Injecting RB-002: Payment API rate limiting...")
    inject_rate_limiting(conn)

    # Verify row counts
    cursor = conn.cursor()
    log_count = cursor.execute("SELECT COUNT(*) FROM api_logs").fetchone()[0]
    metric_count = cursor.execute("SELECT COUNT(*) FROM system_metrics").fetchone()[0]

    print(f"\n[DONE] Database seeded at {DB_PATH}")
    print(f"   api_logs:       {log_count:,} rows")
    print(f"   system_metrics: {metric_count:,} rows")

    conn.close()


if __name__ == "__main__":
    main()
