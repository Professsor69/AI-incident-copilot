"""
Data Seeding Engine — Phase 2.

Generates 3 days of deterministic, reproducible observability data (2026-10-12 to 2026-10-15):
  - Healthy baseline traffic across 5 microservices
  - RB-002 (2026-10-12 18:00): Payment API rate limiting (dep-2b4f1e)
  - RB-006 (2026-10-13 08:30): Auth service Python memory leak & OOM (dep-4c91d2)
  - RB-005 (2026-10-13 15:30): Order service Postgres N+1 slow queries (dep-7e3a0b)
  - RB-008 (2026-10-14 03:00): Auth service TLS certificate expiration (no deploy)
  - RB-015 (2026-10-14 10:15): Inventory service circuit breaker tripped open (dep-9a12f4)
  - RB-001 (2026-10-14 14:00): Checkout DB connection pool exhaustion (dep-8f7a9c)

Usage:
    poetry run python scripts/seed_db.py
"""

import os
import random
import sqlite3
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
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        conn.executescript(f.read())
    return conn


def _insert_telemetry(
    conn: sqlite3.Connection,
    logs: list[tuple],
    metrics: list[tuple],
) -> None:
    """Bulk-inserts log and metric rows and commits."""
    cursor = conn.cursor()
    if logs:
        cursor.executemany(
            "INSERT INTO api_logs "
            "(timestamp, trace_id, service_name, endpoint, status_code, latency_ms, error_message) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            logs,
        )
    if metrics:
        cursor.executemany(
            "INSERT INTO system_metrics "
            "(timestamp, service_name, cpu_percent, memory_mb, active_connections, max_connections) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            metrics,
        )
    conn.commit()


def generate_healthy_traffic(
    conn: sqlite3.Connection, start_time: datetime, end_time: datetime
) -> None:
    """Generates baseline, healthy logs and metrics for all services."""
    current_time = start_time
    logs: list[tuple] = []
    metrics: list[tuple] = []

    endpoints = [
        ("checkout-service", "/checkout"),
        ("checkout-service", "/cart"),
        ("payment-gateway", "/charge"),
        ("auth-service", "/verify"),
        ("auth-service", "/token"),
        ("order-service", "/orders"),
        ("inventory-service", "/catalog"),
    ]
    services = [
        "checkout-service",
        "payment-gateway",
        "auth-service",
        "order-service",
        "inventory-service",
    ]

    while current_time < end_time:
        for service, endpoint in endpoints:
            logs.append(
                (
                    current_time.isoformat(),
                    f"trace-{random.randint(10000, 99999)}",
                    service,
                    endpoint,
                    200 if random.random() > 0.05 else 400,
                    random.randint(20, 150),
                    None,
                )
            )

        if current_time.second == 0:
            for service in services:
                metrics.append(
                    (
                        current_time.isoformat(),
                        service,
                        random.uniform(20.0, 45.0),
                        random.uniform(200.0, 512.0),
                        random.randint(10, 25),
                        100,
                    )
                )

        current_time += timedelta(seconds=10)

    _insert_telemetry(conn, logs, metrics)
    print(f"  ✓ Healthy traffic: {len(logs)} log rows, {len(metrics)} metric rows")


def inject_db_exhaustion(conn: sqlite3.Connection) -> None:
    """Injects RB-001 incident: DB connection pool exhaustion (2026-10-14 14:00)."""
    incident_start = datetime(2026, 10, 14, 14, 0, 0)
    logs: list[tuple] = []
    metrics: list[tuple] = []

    for i in range(120):
        current = incident_start + timedelta(seconds=i)
        logs.append(
            (
                current.isoformat(),
                f"trace-err-checkout-{i}",
                "checkout-service",
                "/checkout",
                503,
                random.randint(5000, 9000),
                "Connection timeout: pool exhausted",
            )
        )
        if i % 10 == 0:
            metrics.append(
                (
                    current.isoformat(),
                    "checkout-service",
                    65.0,
                    512.0,
                    30,
                    30,
                )
            )

    _insert_telemetry(conn, logs, metrics)
    print(f"  ✓ RB-001 injected: {len(logs)} error logs, {len(metrics)} metric samples")


def inject_rate_limiting(conn: sqlite3.Connection) -> None:
    """Injects RB-002 incident: Third-party payment API rate limiting (2026-10-12 18:00)."""
    incident_start = datetime(2026, 10, 12, 18, 0, 0)
    logs: list[tuple] = []
    metrics: list[tuple] = []

    for i in range(180):
        current = incident_start + timedelta(seconds=i)
        status = 429 if i % 3 != 0 else 504
        error = (
            "429 Too Many Requests: Stripe rate limit exceeded"
            if status == 429
            else "504 Gateway Timeout: upstream connection refused"
        )
        logs.append(
            (
                current.isoformat(),
                f"trace-err-payment-{i}",
                "payment-gateway",
                "/charge",
                status,
                random.randint(2000, 8000),
                error,
            )
        )
        if i % 10 == 0:
            metrics.append(
                (
                    current.isoformat(),
                    "payment-gateway",
                    random.uniform(20.0, 35.0),
                    random.uniform(200.0, 400.0),
                    random.randint(5, 15),
                    100,
                )
            )

    _insert_telemetry(conn, logs, metrics)
    print(f"  ✓ RB-002 injected: {len(logs)} error logs, {len(metrics)} metric samples")


def inject_memory_leak(conn: sqlite3.Connection) -> None:
    """Injects RB-006 incident: Python memory leak & GC pressure (2026-10-13 08:30–09:05)."""
    ramp_start = datetime(2026, 10, 13, 8, 30, 0)
    logs: list[tuple] = []
    metrics: list[tuple] = []

    # 30-minute monotonic memory climb before OOM kills
    for minute in range(30):
        current = ramp_start + timedelta(minutes=minute)
        mem_mb = 380.0 + minute * 20.5  # climbs to ~975MB
        metrics.append(
            (
                current.isoformat(),
                "auth-service",
                45.0 + minute * 0.8,
                round(mem_mb, 1),
                random.randint(15, 25),
                100,
            )
        )
        if minute >= 20:
            logs.append(
                (
                    current.isoformat(),
                    f"trace-gc-auth-{minute}",
                    "auth-service",
                    "/verify",
                    200,
                    random.randint(1800, 3900),
                    "ERR_GC_PRESSURE: stop-the-world GC pause > 1.5s",
                )
            )

    # 5-minute OOM crash / 502 wave starting at 09:00
    oom_start = datetime(2026, 10, 13, 9, 0, 0)
    for i in range(90):
        current = oom_start + timedelta(seconds=i * 2)
        logs.append(
            (
                current.isoformat(),
                f"trace-oom-auth-{i}",
                "auth-service",
                "/verify",
                502,
                random.randint(2500, 4500),
                "OOM_KILLER: worker killed (exceeded 1024MB limit)",
            )
        )

    _insert_telemetry(conn, logs, metrics)
    print(f"  ✓ RB-006 injected: {len(logs)} logs, {len(metrics)} metric samples")


def inject_n_plus_one_queries(conn: sqlite3.Connection) -> None:
    """Injects RB-005 incident: Postgres N+1 slow query regression (2026-10-13 15:30)."""
    incident_start = datetime(2026, 10, 13, 15, 30, 0)
    logs: list[tuple] = []
    metrics: list[tuple] = []

    for i in range(150):
        current = incident_start + timedelta(seconds=i * 2)
        is_timeout = i % 4 == 0
        logs.append(
            (
                current.isoformat(),
                f"trace-slow-orders-{i}",
                "order-service",
                "/orders",
                504 if is_timeout else 200,
                random.randint(2400, 4600),
                "ERR_SLOW_QUERY: statement timeout exceeded (>2500ms)" if is_timeout else None,
            )
        )
        if i % 10 == 0:
            metrics.append(
                (
                    current.isoformat(),
                    "order-service",
                    random.uniform(86.0, 96.0),
                    random.uniform(420.0, 520.0),
                    random.randint(18, 28),  # pool NOT exhausted
                    100,
                )
            )

    _insert_telemetry(conn, logs, metrics)
    print(f"  ✓ RB-005 injected: {len(logs)} logs, {len(metrics)} metric samples")


def inject_tls_expiry(conn: sqlite3.Connection) -> None:
    """Injects RB-008 incident: TLS certificate expiration with no deploy (2026-10-14 03:00)."""
    incident_start = datetime(2026, 10, 14, 3, 0, 0)
    logs: list[tuple] = []
    metrics: list[tuple] = []

    for i in range(120):
        current = incident_start + timedelta(seconds=i)
        logs.append(
            (
                current.isoformat(),
                f"trace-tls-auth-{i}",
                "auth-service",
                "/token",
                502,
                random.randint(15, 65),
                "ERR_TLS_CERT_EXPIRED: certificate verify failed (expired)",
            )
        )
        if i % 15 == 0:
            metrics.append(
                (
                    current.isoformat(),
                    "auth-service",
                    random.uniform(18.0, 28.0),
                    random.uniform(220.0, 320.0),
                    random.randint(5, 12),
                    100,
                )
            )

    _insert_telemetry(conn, logs, metrics)
    print(f"  ✓ RB-008 injected: {len(logs)} logs, {len(metrics)} metric samples")


def inject_circuit_breaker_open(conn: sqlite3.Connection) -> None:
    """Injects RB-015 incident: Fast-fail circuit breaker open (2026-10-14 10:15)."""
    incident_start = datetime(2026, 10, 14, 10, 15, 0)
    logs: list[tuple] = []
    metrics: list[tuple] = []

    for i in range(120):
        current = incident_start + timedelta(seconds=i)
        logs.append(
            (
                current.isoformat(),
                f"trace-cb-inv-{i}",
                "inventory-service",
                "/catalog",
                503,
                random.randint(2, 9),  # Ultra-low latency fast-fail (<10ms)
                "ERR_CIRCUIT_OPEN: Upstream dependency circuit breaker is OPEN",
            )
        )
        if i % 15 == 0:
            metrics.append(
                (
                    current.isoformat(),
                    "inventory-service",
                    random.uniform(12.0, 22.0),
                    random.uniform(200.0, 300.0),
                    random.randint(3, 10),
                    100,
                )
            )

    _insert_telemetry(conn, logs, metrics)
    print(f"  ✓ RB-015 injected: {len(logs)} logs, {len(metrics)} metric samples")


def main() -> None:
    print("[START] Seeding deterministic observability database...")
    random.seed(42)

    conn = setup_db()
    print(f"  * Schema initialised at {DB_PATH}")

    start_time = datetime(2026, 10, 12, 0, 0, 0)
    end_time = datetime(2026, 10, 15, 0, 0, 0)

    print("\n[DATA] Generating healthy baseline traffic (3 days, 5 services)...")
    generate_healthy_traffic(conn, start_time, end_time)

    print("\n[INCIDENTS] Injecting 6 distinct failure scenarios...")
    inject_rate_limiting(conn)
    inject_memory_leak(conn)
    inject_n_plus_one_queries(conn)
    inject_tls_expiry(conn)
    inject_circuit_breaker_open(conn)
    inject_db_exhaustion(conn)

    cursor = conn.cursor()
    log_count = cursor.execute("SELECT COUNT(*) FROM api_logs").fetchone()[0]
    metric_count = cursor.execute("SELECT COUNT(*) FROM system_metrics").fetchone()[0]

    print(f"\n[DONE] Database seeded at {DB_PATH}")
    print(f"   api_logs:       {log_count:,} rows")
    print(f"   system_metrics: {metric_count:,} rows")

    conn.close()


if __name__ == "__main__":
    main()
