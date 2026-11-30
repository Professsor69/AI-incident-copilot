# RB-013: Disk Space Exhaustion from Unrotated Logs

## Trigger / Symptoms
- `api_logs` shows `500 Internal Server Error` spikes across write or audit-logged endpoints.
- `api_logs` contains `OSError: [Errno 28] No space left on device` (`ENOSPC`) or `sqlite3.OperationalError: database or disk is full`.
- `system_metrics` shows normal `cpu_percent`, `memory_mb`, and `active_connections` (disk I/O saturation is not reflected in RAM/CPU).

## Triage / Investigation Steps
1. Query `api_logs` for `ENOSPC` or `No space left on device` across services.
2. Query `system_metrics` to rule out CPU, memory, and connection pool bottlenecks.
3. Check `mock_deploys.json` for debug-level verbose request logging or disabled log rotation changes.

## Root Cause
Verbose debug logging or unrotated WAL/temp files filled the container ephemeral volume to 100% capacity, causing SQLite writes, temp file creation, and request logging to fail with `ENOSPC`.

## Remediation / Fix
1. Truncate or compress rotated log files and temporary artifacts on the affected volume.
2. Revert debug log verbosity in production config (`LOG_LEVEL=INFO`) and configure logrotate / max-size caps.
3. Attach persistent log shipping (stdout -> central collector) rather than buffering logs on local container disk.
