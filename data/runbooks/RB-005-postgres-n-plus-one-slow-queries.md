# RB-005: Postgres Slow Queries (N+1 Regression)

## Trigger / Symptoms
- `api_logs` shows `latency_ms` degrading to 2000–4500ms on `/orders` and `/checkout` endpoints, often returning `200` slowly or `504 Gateway Timeout` under load.
- `api_logs` may include `ERR_SLOW_QUERY` or `statement timeout exceeded` warnings.
- `system_metrics` shows CPU climbing above 85% while `active_connections` remains below `max_connections`.

## Triage / Investigation Steps
1. Query `api_logs` for elevated `latency_ms` (>2000ms) on `/orders` and compare error codes (`504` timeouts vs `200` slow responses).
2. Query `system_metrics` to confirm high CPU utilization with healthy `active_connections` headroom.
3. Check `mock_deploys.json` for recent ORM, serialization, or query-builder changes lacking eager loading (`selectinload` / `JOIN`).

## Root Cause
A recent code change introduced an N+1 query pattern inside a loop (issuing one SQL query per line item instead of a batched `IN` or `JOIN` query), overwhelming database CPU and inflating request latency.

## Remediation / Fix
1. Roll back the deployment that introduced the unbatched ORM loop.
2. Replace lazy-loaded relationship loops with eager loading (`JOIN` or batched `WHERE id IN (...)`).
3. Add query-count assertions in integration tests and set `pg_stat_statements` alerts for sudden query-per-request increases.
