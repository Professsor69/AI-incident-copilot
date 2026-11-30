# RB-019: Webhook Queue Poison Pill Crash Loop

## Trigger / Symptoms
- `api_logs` shows repeating bursts of `500 Internal Server Error` on `/webhook` or background event consumers every few seconds.
- `api_logs` contains `ERR_POISON_PILL` or `ValidationError: malformed webhook payload` for the same `trace_id` / event ID repeatedly.
- `system_metrics` shows elevated `cpu_percent` (70–90%) and worker restarts while normal checkout/payment endpoints remain unaffected.

## Triage / Investigation Steps
1. Query `api_logs` for repeated `500` errors on `/webhook` and check if the same payload/event ID is retried in a tight loop.
2. Query `system_metrics` to confirm CPU spikes on the webhook worker without exhausting DB connections.
3. Check `mock_deploys.json` for webhook schema parser updates or dead-letter queue (DLQ) retry-limit changes.

## Root Cause
A malformed third-party webhook payload fails schema validation or crashes the worker before the message is acknowledged (`ACK`). Without a `max_retries` limit and dead-letter queue, the broker redelivers the poison pill endlessly.

## Remediation / Fix
1. Quarantine or purge the offending poison message ID to a dead-letter queue (DLQ).
2. Configure strict `max_retries` (e.g., 3 attempts with exponential backoff) before moving unprocessable events to the DLQ.
3. Return HTTP `200`/`400` (non-retryable) on permanent schema validation errors instead of `500`.
