# RB-004: Redis Connection Pool Exhaustion

## Trigger / Symptoms
- `api_logs` shows `503 Service Unavailable` errors on `/cart` and `/session` endpoints.
- `api_logs` records `ERR_REDIS_POOL_503` or `redis.exceptions.TimeoutError: Timeout reading from socket` with `latency_ms` between 2000ms and 5000ms.
- `system_metrics` shows normal CPU (<50%) while `active_connections` to the cache layer hit the client pool ceiling.

## Triage / Investigation Steps
1. Query `api_logs` for `ERR_REDIS_POOL_503` and verify whether errors are isolated to session/cart routes rather than `/charge`.
2. Query `system_metrics` to distinguish Redis client pool saturation from CPU exhaustion.
3. Check `mock_deploys.json` for recent changes to Redis `max_connections`, socket timeouts, or unclosed pipeline/pubsub connections.

## Root Cause
Application workers are leaking Redis connections (for example, failing to release pubsub or blocking `BLPOP` connections) or a configuration change reduced the client `max_connections` pool below peak concurrency.

## Remediation / Fix
1. Audit recent PRs for unclosed Redis clients or blocking commands sharing the default connection pool.
2. Increase Redis client `max_connections` and set `health_check_interval` with strict `socket_timeout`.
3. Roll back the offending deployment and restart affected worker pods to clear leaked sockets.
