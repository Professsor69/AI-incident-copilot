# RB-003: Redis Cache Stampede (Thundering Herd)

## Trigger / Symptoms
- `api_logs` shows a sharp spike in `503 Service Unavailable` and `504 Gateway Timeout` errors on read-heavy endpoints (`/catalog`, `/checkout`).
- `api_logs` shows `latency_ms` jumping from <50ms to >3000ms with error `ERR_CACHE_STAMPEDE` or `DB query timeout during cache miss`.
- `system_metrics` shows database-backed services spiking to >85% CPU and `active_connections` surging right after a popular cache key TTL expires.

## Triage / Investigation Steps
1. Query `api_logs` for the affected window to check if latency spikes correlate with `ERR_CACHE_STAMPEDE` on `/catalog` or `/checkout`.
2. Query `system_metrics` to confirm sudden CPU and `active_connections` saturation without a steady ramp-up.
3. Check `mock_deploys.json` to verify whether a recent deployment shortened cache TTLs or removed singleflight / request coalescing locks.

## Root Cause
A high-traffic cache key expired simultaneously across many concurrent requests. Every worker missed the cache at once and hammered the primary database with identical expensive queries, saturating DB CPU and connection slots.

## Remediation / Fix
1. Enable request coalescing (`singleflight`) or probabilistic early expiration on hot cache keys.
2. Add jitter to Redis TTL values so keys do not expire simultaneously.
3. Temporarily serve stale-while-revalidate responses or warm the hot keys manually to relieve database load.
