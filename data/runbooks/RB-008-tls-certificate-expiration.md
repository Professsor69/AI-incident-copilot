# RB-008: TLS Certificate Expiration

## Trigger / Symptoms
- `api_logs` shows a sudden cliff to near-100% `502 Bad Gateway` or `503 Service Unavailable` errors on `auth-service` or outbound HTTPS integrations.
- `api_logs` logs `ERR_TLS_CERT_EXPIRED` or `ssl.SSLCertVerificationError: certificate verify failed: certificate has expired`.
- `system_metrics` shows normal CPU, memory, and connection counts — requests fail immediately during the TLS handshake (`latency_ms` <100ms).

## Triage / Investigation Steps
1. Query `api_logs` for `ERR_TLS_CERT_EXPIRED` or `SSLCertVerificationError` and note the exact minute errors jumped from 0% to ~100%.
2. Query `system_metrics` to verify there is no CPU, memory, or DB connection exhaustion.
3. Check `mock_deploys.json` — a clean deploy history confirms this is a time-triggered certificate expiry rather than a bad code push.

## Root Cause
An ingress TLS certificate or internal mTLS/webhook CA bundle expired because automated renewal (cert-manager / ACME) failed silently or was misconfigured.

## Remediation / Fix
1. Renew and reload the expired TLS certificate in the ingress controller / secrets manager immediately.
2. Verify certificate chain validity (`openssl s_client -connect ...`) across all replicas.
3. Add Prometheus/alerting monitors for certificate expiry at 30, 14, and 7 days remaining.
