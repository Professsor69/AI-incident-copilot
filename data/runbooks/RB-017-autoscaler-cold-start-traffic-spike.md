# RB-017: Autoscaler Cold-Start Lag During Traffic Spike

## Trigger / Symptoms
- `api_logs` shows `503 Service Unavailable` and `429` queue-overflow errors across all endpoints during a sudden traffic surge.
- `api_logs` logs `ERR_QUEUE_OVERFLOW` or `upstream connect error: connection queue full` with latency rising to 1500–4000ms.
- `system_metrics` shows `cpu_percent` spiking to 90–100% and `active_connections` elevated, with **no recent deployment**.

## Triage / Investigation Steps
1. Query `api_logs` to compare total request volume per minute against the 3-day baseline to detect a sudden 3x–5x traffic burst.
2. Query `system_metrics` to confirm CPU saturation across existing replicas.
3. Check `mock_deploys.json` to verify no recent PR changed config — confirming an organic/bot traffic spike outpacing Horizontal Pod Autoscaler (HPA) cold-start time.

## Root Cause
An unannounced promotional campaign or bot burst multiplied incoming traffic faster than HPA scaling + container image pull + model/cache warm-up could bring new replicas online.

## Remediation / Fix
1. Manually increase minimum replica count (`minReplicas`) ahead of expected peaks or enable predictive/scheduled autoscaling.
2. Enforce edge rate limiting / WAF rules if traffic originates from abusive scrapers.
3. Optimize container startup readiness probes and pre-warm caches so new pods accept traffic within seconds.
