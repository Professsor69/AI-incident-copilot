# RB-009: Internal DNS Resolution Failure

## Trigger / Symptoms
- `api_logs` shows spikes of `503 Service Unavailable` with error `ERR_DNS_NXDOMAIN` or `socket.gaierror: [Errno -2] Name or service not known`.
- Failures occur fast (`latency_ms` <200ms) across service-to-service calls (e.g., `checkout-service` calling `payment-gateway` or `inventory-service`).
- `system_metrics` CPU, memory, and DB connections remain completely healthy.

## Triage / Investigation Steps
1. Query `api_logs` for `ERR_DNS_NXDOMAIN` or `Name or service not known` across multiple downstream endpoints.
2. Query `system_metrics` to confirm backend resource metrics are normal.
3. Check `mock_deploys.json` for service hostname/env var typos or CoreDNS/VPC configuration changes.

## Root Cause
Either a deployment introduced an invalid internal service hostname, or the cluster DNS resolver (CoreDNS / kube-dns) experienced pod crash-loops or `ndots` rate throttling, causing lookups to fail with NXDOMAIN/SERVFAIL.

## Remediation / Fix
1. Check recent environment variable or config changes for misspelled service URLs and roll back if found.
2. Inspect and restart unhealthy CoreDNS pods, and enable `NodeLocal DNSCache` to reduce resolver load.
3. Use fully qualified cluster DNS names with trailing dots where appropriate to minimize search-domain amplification.
