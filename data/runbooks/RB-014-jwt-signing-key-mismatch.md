# RB-014: JWT Signing Key Rotation Mismatch

## Trigger / Symptoms
- `api_logs` shows a sharp spike in `401 Unauthorized` and `403 Forbidden` responses on `auth-service` (`/verify`, `/token`) and authenticated API routes.
- `api_logs` logs `ERR_JWT_INVALID_SIG` or `jwt.exceptions.InvalidSignatureError: Signature verification failed`.
- `system_metrics` shows completely normal CPU, memory, and `latency_ms` (<30ms).

## Triage / Investigation Steps
1. Query `api_logs` for `401` spikes and `ERR_JWT_INVALID_SIG` on `auth-service` and downstream services.
2. Query `system_metrics` to confirm there is no resource exhaustion or latency degradation.
3. Check `mock_deploys.json` for key rotation commits, JWKS endpoint updates, or secret-sync deployments on `auth-service`.

## Root Cause
`auth-service` began signing tokens with a new private key (`kid`) before downstream services refreshed their JWKS public key cache (or without dual-key grace period), causing valid users to fail verification.

## Remediation / Fix
1. Publish both the previous and new public keys in the JWKS endpoint during a 24-hour overlap window.
2. Force a JWKS cache refresh or roll back the signing key activation until all verifiers recognize the new `kid`.
3. Add automated dual-key canary validation before switching active signing keys.
