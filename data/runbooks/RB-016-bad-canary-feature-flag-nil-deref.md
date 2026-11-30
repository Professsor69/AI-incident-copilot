# RB-016: Bad Canary Release / Null Dereference Regression

## Trigger / Symptoms
- `api_logs` shows `500 Internal Server Error` spikes on a specific endpoint (`/checkout` or `/orders`) with normal `latency_ms` (<100ms).
- `api_logs` records Python exceptions such as `ERR_UNHANDLED_500`, `KeyError`, or `AttributeError: 'NoneType' object has no attribute ...`.
- `system_metrics` remains completely healthy across CPU, memory, and DB connections.

## Triage / Investigation Steps
1. Query `api_logs` for `500` status codes and inspect `error_message` for `KeyError` or `AttributeError` stack traces.
2. Query `system_metrics` to confirm normal resource utilization.
3. Check `mock_deploys.json` for a code push or feature-flag rollout deployed within 15 minutes of the first `500` error.

## Root Cause
A newly deployed canary release or feature flag assumed an optional field (e.g., `discount_code` or `shipping_metadata`) is always present on the payload, throwing unhandled exceptions for standard requests.

## Remediation / Fix
1. Immediately roll back the canary deployment or disable the offending feature flag.
2. Add defensive `.get()` / Pydantic schema defaults for optional fields and handle `None` explicitly.
3. Add regression unit tests covering payloads without optional attributes before re-deploying.
