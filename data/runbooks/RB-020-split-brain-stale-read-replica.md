# RB-020: Database Read Replica Replication Lag

## Trigger / Symptoms
- `api_logs` shows `404 Not Found` errors immediately after a `POST /orders` or `POST /checkout` succeeded (`read-after-write inconsistency`).
- `api_logs` logs `ERR_REPLICA_LAG` or `Order not found on read replica` with normal `latency_ms` (<100ms).
- `system_metrics` shows normal API CPU, memory, and `active_connections` (the lag is between the primary Postgres node and the async read replica).

## Triage / Investigation Steps
1. Query `api_logs` for `404` errors on `GET /orders/{id}` occurring milliseconds after a `201 Created` write on the same service.
2. Query `system_metrics` to confirm healthy API and connection pool metrics.
3. Check `mock_deploys.json` for changes routing read-after-write queries to the read replica or running heavy analytical batch jobs on the replica.

## Root Cause
High write volume or long-running analytics queries on the Postgres read replica caused WAL replay lag (>30 seconds), so subsequent `GET` requests routed to the replica failed to see newly committed rows.

## Remediation / Fix
1. Route read-after-write critical paths (order confirmation, payment status checks) explicitly to the primary database node.
2. Isolate heavy analytical queries to a dedicated reporting replica so transactional read replicas stay under 100ms lag.
3. Monitor `pg_stat_replication` replay lag and automatically fail over reads to primary when lag exceeds 1 second.
