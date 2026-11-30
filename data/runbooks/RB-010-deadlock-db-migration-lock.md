# RB-010: Database Migration Lock Contention and Deadlocks

## Trigger / Symptoms
- `api_logs` shows `500 Internal Server Error` and `503` spikes on write endpoints (`/checkout`, `/orders`) immediately following a schema migration deploy.
- `api_logs` contains `ERR_PG_LOCK_TIMEOUT` or `deadlock detected` / `canceling statement due to lock timeout`.
- `system_metrics` shows `active_connections` elevated as transactions queue behind an `ACCESS EXCLUSIVE` table lock.

## Triage / Investigation Steps
1. Query `api_logs` for `ERR_PG_LOCK_TIMEOUT` or `deadlock detected` on write endpoints.
2. Query `system_metrics` to see if `active_connections` jumped concurrently with the write failures.
3. Check `mock_deploys.json` for a recent database migration PR (`ALTER TABLE ... ADD COLUMN` with lock or index creation without `CONCURRENTLY`).

## Root Cause
An unguarded DDL migration acquired an `ACCESS EXCLUSIVE` lock on a hot production table (e.g., `orders` or `payments`), blocking all concurrent reads/writes and triggering lock-wait timeouts and deadlocks.

## Remediation / Fix
1. Terminate the blocking migration session (`pg_terminate_backend`) to immediately restore normal traffic.
2. Rewrite the migration using non-blocking patterns (`CREATE INDEX CONCURRENTLY`, expand-and-contract column migrations, explicit `lock_timeout = '2s'`).
3. Roll back application code expecting the new schema until the safe migration completes.
