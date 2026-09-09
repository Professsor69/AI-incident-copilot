-- AI Incident Copilot — SQLite Observability Schema
-- Simulates a standard observability backend with separate tables for
-- API logs and system metrics. Indexes are on (timestamp, service_name)
-- because the Agent's SQL tools always filter by time window + service.

-- Drop existing tables for clean generation
DROP TABLE IF EXISTS api_logs;
DROP TABLE IF EXISTS system_metrics;

CREATE TABLE api_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME NOT NULL,
    trace_id TEXT NOT NULL,
    service_name TEXT NOT NULL,
    endpoint TEXT NOT NULL,
    status_code INTEGER NOT NULL,
    latency_ms INTEGER NOT NULL,
    error_message TEXT
);

CREATE TABLE system_metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp DATETIME NOT NULL,
    service_name TEXT NOT NULL,
    cpu_percent REAL NOT NULL,
    memory_mb REAL NOT NULL,
    active_connections INTEGER,
    max_connections INTEGER
);

-- Indexes are critical here because the Agent's SQL tools will query by time range
CREATE INDEX idx_logs_timestamp_service ON api_logs(timestamp, service_name);
CREATE INDEX idx_metrics_timestamp_service ON system_metrics(timestamp, service_name);
