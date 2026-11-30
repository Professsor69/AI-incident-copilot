# RB-011: Kafka Consumer Lag and Event Backlog

## Trigger / Symptoms
- `api_logs` shows HTTP `200`/`202` ingress responses succeeding normally, but downstream endpoints (`/orders/status`, `/inventory`) report stale data or `ERR_QUEUE_LAG_HIGH` warnings.
- `api_logs` shows async worker timeout errors (`ConsumerGroup rebalance loop` or `CommitFailedError`).
- `system_metrics` shows elevated `memory_mb` on worker consumers while API gateway CPU stays low.

## Triage / Investigation Steps
1. Query `api_logs` for `ERR_QUEUE_LAG_HIGH`, `CommitFailedError`, or downstream stale-state errors on `order-service` / `inventory-service`.
2. Query `system_metrics` to verify API ingress CPU is normal while worker memory usage is elevated.
3. Check `mock_deploys.json` for consumer batch-size changes, slower message handlers, or `max.poll.interval.ms` reductions.

## Root Cause
Message processing time exceeded `max.poll.interval.ms`, triggering continuous Kafka consumer group rebalances that halted offset commits and caused the partition backlog to grow rapidly.

## Remediation / Fix
1. Roll back consumer handler changes or increase `max.poll.interval.ms` / decrease `max.poll.records`.
2. Scale out consumer replicas up to the topic partition count to drain the backlog faster.
3. Route non-retryable poison messages to a dead-letter topic (DLT) so one bad event cannot block the partition.
