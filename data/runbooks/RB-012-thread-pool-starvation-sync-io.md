# RB-012: Async Thread Pool Starvation from Blocking I/O

## Trigger / Symptoms
- `api_logs` shows `504 Gateway Timeout` errors with `latency_ms` >8000ms on async endpoints.
- `api_logs` includes `ERR_THREAD_STARVATION` or `anyio.WouldBlock` / `Event loop stalled waiting for I/O`.
- `system_metrics` shows low `cpu_percent` (<25%) and normal `memory_mb` even though throughput has collapsed.

## Triage / Investigation Steps
1. Query `api_logs` for `ERR_THREAD_STARVATION` and high latency across multiple endpoints despite low traffic volume.
2. Query `system_metrics` to notice the hallmark signature: low CPU + high request latency (threads are sleeping/blocked on synchronous network I/O).
3. Check `mock_deploys.json` for synchronous `requests.get`, `time.sleep`, or blocking SDK calls added inside `async def` routes.

## Root Cause
A synchronous blocking HTTP or database library was invoked directly inside an `async def` FastAPI endpoint (or exhausted AnyIO's default 40-thread worker pool), freezing the event loop until upstream sockets timed out.

## Remediation / Fix
1. Replace blocking `requests` / `time.sleep` calls with `httpx.AsyncClient` and `asyncio.sleep`.
2. Enforce strict connect/read timeouts on all outbound HTTP clients.
3. Roll back the offending PR immediately if an async client migration is non-trivial.
