# RB-006: Python Memory Leak and GC Pressure

## Trigger / Symptoms
- `api_logs` shows intermittent `502 Bad Gateway` and `503` errors as worker processes are killed and restarted by the container orchestrator (`OOM_KILLER`).
- `api_logs` shows periodic latency spikes (1500–4000ms) caused by stop-the-world Python garbage collection pauses (`ERR_GC_PRESSURE`).
- `system_metrics` shows `memory_mb` climbing monotonically toward the container limit (e.g., >900MB) without dropping back down.

## Triage / Investigation Steps
1. Query `system_metrics` over the past 2–4 hours to observe a monotonic upward slope in `memory_mb` rather than a sudden step change.
2. Query `api_logs` for `OOM_KILLER` or `502 Bad Gateway` bursts coinciding with memory drops (indicating pod restarts).
3. Check `mock_deploys.json` for new in-memory caches, unbounded module-level lists/dicts, or large response payload buffering.

## Root Cause
An unbounded in-memory structure (such as a dict cache without `maxsize` eviction, or retained exception tracebacks/closures) prevents Python's garbage collector from reclaiming memory, driving GC thrashing and eventual OOM kills.

## Remediation / Fix
1. Roll back the commit introducing the unbounded cache or memory buffer.
2. Replace raw `dict` caches with bounded LRU caches (`functools.lru_cache(maxsize=...)` or Redis).
3. Restart affected pods immediately as a temporary mitigation and capture a `tracemalloc` snapshot before scaling down.
