# RB-001: DB Connection Pool Exhaustion

## Trigger / Symptoms
- `api_logs` shows a massive spike in `503 Service Unavailable` errors with `"Connection timeout: pool exhausted"`.
- `api_logs` shows `latency_ms` > 5000ms for database-heavy endpoints (e.g., `/checkout`, `/cart`).
- `system_metrics` shows `active_connections` hitting or exceeding `max_connections` (DB connection pool exhaustion).

## Triage / Investigation Steps
1. Query `api_logs` for the affected time window to confirm the 503 spike on checkout services.
2. Query `system_metrics` to compare `active_connections` against the pool limit.
3. Check deployment history (`mock_deploys.json`) to see if a recent PR reduced the connection timeout or pool size.

## Root Cause
The application is opening connections to the database but failing to return them to the pool, or a recent configuration change artificially lowered the pool limit causing immediate starvation.

## Remediation / Fix
1. Temporarily increase `max_connections` in the environment config.
2. If a recent deploy caused this, issue a rollback of the latest PR.
3. Restart the affected service pods to forcefully release hung connections.
