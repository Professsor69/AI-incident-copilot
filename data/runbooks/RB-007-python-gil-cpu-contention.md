# RB-007: Python GIL and Event Loop CPU Contention

## Trigger / Symptoms
- `api_logs` shows widespread `504 Gateway Timeout` errors across unrelated endpoints on the same service, with `latency_ms` >4000ms.
- `api_logs` contains `ERR_EVENT_LOOP_BLOCKED` or health-check timeout failures.
- `system_metrics` shows `cpu_percent` pinned near 95–100% on a single core/worker while `memory_mb` and `active_connections` remain normal.

## Triage / Investigation Steps
1. Query `system_metrics` to confirm `cpu_percent` >= 90% paired with normal `memory_mb` and normal `active_connections`.
2. Query `api_logs` to see if even lightweight endpoints (like `/health` or `/cart`) experience multi-second latency simultaneously.
3. Check `mock_deploys.json` for CPU-intensive synchronous code (PDF/image processing, heavy JSON parsing, or catastrophic regex backtracking) inside `async def` handlers.

## Root Cause
CPU-bound synchronous work or catastrophic regex backtracking (ReDoS) is executing directly on the `asyncio` event loop thread, holding the Python GIL and starving all concurrent coroutines.

## Remediation / Fix
1. Roll back the deployment that introduced CPU-bound work or unguarded regex patterns in async routes.
2. Offload CPU-heavy tasks to `ProcessPoolExecutor` or an async background worker queue (Celery/RQ).
3. Enforce input length limits and linear-time regex engines (`re2`) on user-supplied strings.
