# RB-015: Upstream Circuit Breaker Tripped Open

## Trigger / Symptoms
- `api_logs` shows `503 Service Unavailable` errors with **ultra-low latency** (`latency_ms` <10ms) because requests fail fast at the breaker.
- `api_logs` logs `ERR_CIRCUIT_OPEN: Upstream dependency circuit breaker is OPEN`.
- `system_metrics` shows low CPU and low `active_connections` on the calling service because requests fail fast before opening sockets.

## Triage / Investigation Steps
1. Query `api_logs` and inspect `latency_ms` on the `503` responses: `<10ms` indicates fast-fail `ERR_CIRCUIT_OPEN` rather than backend socket wait timeouts.
2. Check upstream service logs (`payment-gateway` or `inventory-service`) for the initial transient fault that tripped the breaker threshold.
3. Check `mock_deploys.json` to see if circuit breaker thresholds (error percentage or cooldown window) were tightened recently.

## Root Cause
A brief downstream blip exceeded the circuit breaker's failure threshold, flipping it to `OPEN`. Even after the upstream service recovered, overly strict half-open probe settings or long cooldown timers kept rejecting valid traffic.

## Remediation / Fix
1. Verify the upstream dependency is healthy, then reset or relax the circuit breaker cooldown period.
2. Tune failure thresholds and minimum request volume (`minimum_calls`) so low-traffic jitter does not trip the breaker prematurely.
3. Serve graceful fallback responses where applicable while the breaker probes recovery.
