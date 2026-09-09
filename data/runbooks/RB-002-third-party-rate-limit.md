# RB-002: Third-Party Payment API Rate Limiting

## Trigger / Symptoms
- `api_logs` shows a spike in `429 Too Many Requests` or `504 Gateway Timeout` errors.
- The errors are isolated to the `payment-gateway` service, specifically the `/charge` endpoint.
- `system_metrics` CPU and Memory remain normal (this is an external block, not internal resource exhaustion).

## Triage / Investigation Steps
1. Query `api_logs` to isolate the status code (429/504) to the payment service.
2. Check if a recent code deployment introduced aggressive retry loops (e.g., retrying 5 times instantly instead of with exponential backoff).

## Root Cause
The upstream provider (e.g., Stripe, PayPal) has rate-limited our IPs because a bug in our code is sending too many requests or retrying failures too aggressively.

## Remediation / Fix
1. Implement exponential backoff for failed upstream requests.
2. Revert any recent PRs that altered retry logic.
3. Contact the upstream vendor to reset the rate limit quota.
