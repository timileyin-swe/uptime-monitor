CREATE TABLE IF NOT EXISTS monitors (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name TEXT NOT NULL,
    url TEXT NOT NULL,
    interval_seconds INTEGER NOT NULL CHECK (interval_seconds >= 30),
    timeout_seconds INTEGER NOT NULL CHECK (timeout_seconds BETWEEN 1 AND 10),
    next_check_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    is_up BOOLEAN,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    failing_since TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS monitors_due ON monitors (next_check_at);

CREATE TABLE IF NOT EXISTS checks (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    monitor_id INTEGER NOT NULL REFERENCES monitors ON DELETE CASCADE,
    checked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    ok BOOLEAN NOT NULL,
    status_code INTEGER,
    response_ms INTEGER,
    error TEXT
);
CREATE INDEX IF NOT EXISTS checks_by_monitor ON checks (monitor_id, checked_at DESC);

CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    monitor_id INTEGER NOT NULL REFERENCES monitors ON DELETE CASCADE,
    started_at TIMESTAMPTZ NOT NULL,
    resolved_at TIMESTAMPTZ
);
-- The database itself guarantees at most one open incident per monitor.
CREATE UNIQUE INDEX IF NOT EXISTS one_open_incident
    ON incidents (monitor_id) WHERE resolved_at IS NULL;
