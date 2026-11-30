# RB-018: CDN Stale Cache and Cache Poisoning

## Trigger / Symptoms
- `api_logs` shows unexpected `403 Forbidden` or mismatched-tenant `200` responses on edge-cached API routes (`/catalog`, `/pricing`).
- `api_logs` logs `ERR_CACHE_POISON_403` or `Vary header missing on authenticated response`.
- `system_metrics` shows unusually *low* backend traffic and completely normal CPU, memory, and DB connections because requests are being served from the CDN edge.

## Triage / Investigation Steps
1. Query `api_logs` for `ERR_CACHE_POISON_403` and check whether origin request counts dropped sharply while edge errors spiked.
2. Query `system_metrics` to verify backend services are idle/healthy.
3. Check `mock_deploys.json` for recent middleware changes altering `Cache-Control` or `Vary` HTTP response headers.

## Root Cause
A middleware change emitted `Cache-Control: public, max-age=3600` without `Vary: Authorization` (or cached an error/geo-restricted `403` response), causing the CDN to serve one user's response or error page to all callers.

## Remediation / Fix
1. Purge the CDN edge cache immediately for the affected route prefixes.
2. Roll back the header middleware change and enforce `Cache-Control: private, no-store` on authenticated/user-specific endpoints.
3. Configure the CDN never to cache `4xx`/`5xx` responses.
