"""PostgreSQL connection and every query the API and worker share."""
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from app.checker import Result

FAILURE_THRESHOLD = 2
SCHEMA = Path(__file__).with_name('schema.sql').read_text(encoding='utf-8')


def connect(url):
    """Open a connection that commits on success and rolls back on error."""
    # Prepared statements are off so hosted connection poolers also work.
    return psycopg.connect(
        url, row_factory=dict_row, connect_timeout=10, prepare_threshold=None
    )


def create_schema(url):
    with connect(url) as conn:
        # The API and worker may start together; let one create tables at a time.
        conn.execute('SELECT pg_advisory_xact_lock(727001)')
        conn.execute(SCHEMA)


def claim_due(conn, limit=20):
    """Reserve due monitors so that two workers never check the same one.

    SKIP LOCKED passes over rows another worker is claiming. Moving
    next_check_at forward now means a crash delays a check, not repeats it.
    """
    return conn.execute(
        '''UPDATE monitors SET next_check_at = now() + make_interval(secs => interval_seconds)
           WHERE id IN (SELECT id FROM monitors WHERE next_check_at <= now()
                        ORDER BY next_check_at LIMIT %s FOR UPDATE SKIP LOCKED)
           RETURNING id, url, timeout_seconds''', (limit,)
    ).fetchall()


def record_result(conn, monitor_id, result: Result):
    """Save one check and open or resolve an incident in the same transaction."""
    monitor = conn.execute(
        'SELECT consecutive_failures FROM monitors WHERE id = %s FOR UPDATE', (monitor_id,)
    ).fetchone()
    if monitor is None:  # deleted while its check was running
        return
    conn.execute(
        '''INSERT INTO checks (monitor_id, ok, status_code, response_ms, error)
           VALUES (%s, %s, %s, %s, %s)''',
        (monitor_id, result.ok, result.status_code, result.response_ms, result.error),
    )
    if result.ok:
        conn.execute(
            '''UPDATE monitors SET is_up = TRUE, consecutive_failures = 0,
                      failing_since = NULL WHERE id = %s''', (monitor_id,))
        conn.execute(
            '''UPDATE incidents SET resolved_at = now()
               WHERE monitor_id = %s AND resolved_at IS NULL''', (monitor_id,))
        return
    down = monitor['consecutive_failures'] + 1 >= FAILURE_THRESHOLD
    conn.execute(
        '''UPDATE monitors SET consecutive_failures = consecutive_failures + 1,
                  failing_since = COALESCE(failing_since, now()),
                  is_up = CASE WHEN %s THEN FALSE ELSE is_up END
           WHERE id = %s''', (down, monitor_id))
    if down:
        conn.execute(
            '''INSERT INTO incidents (monitor_id, started_at)
               SELECT id, failing_since FROM monitors WHERE id = %s
               ON CONFLICT (monitor_id) WHERE resolved_at IS NULL DO NOTHING''', (monitor_id,))


def summary(conn, monitor_id, hours):
    return conn.execute(
        '''SELECT COUNT(*) AS checks,
                  ROUND(100.0 * COUNT(*) FILTER (WHERE ok) / NULLIF(COUNT(*), 0), 2)::float
                      AS uptime_percent,
                  ROUND(AVG(response_ms) FILTER (WHERE ok))::int AS average_ms,
                  ROUND(PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY response_ms)
                      FILTER (WHERE ok))::int AS p95_ms
           FROM checks
           WHERE monitor_id = %s AND checked_at >= now() - make_interval(hours => %s)''',
        (monitor_id, hours),
    ).fetchone()


def status_rows(conn):
    """One row per monitor for the public page, with its latest 30 checks."""
    return conn.execute(
        '''SELECT m.name, m.is_up, day.uptime_percent, day.average_ms,
                  COALESCE(recent.results, '{}') AS results
           FROM monitors m
           LEFT JOIN LATERAL (
               SELECT ROUND(100.0 * COUNT(*) FILTER (WHERE ok) / NULLIF(COUNT(*), 0), 2)::float
                          AS uptime_percent,
                      ROUND(AVG(response_ms) FILTER (WHERE ok))::int AS average_ms
               FROM checks WHERE monitor_id = m.id AND checked_at >= now() - interval '24 hours'
           ) day ON TRUE
           LEFT JOIN LATERAL (
               SELECT ARRAY_AGG(ok ORDER BY checked_at, id) AS results
               FROM (SELECT id, ok, checked_at FROM checks WHERE monitor_id = m.id
                     ORDER BY checked_at DESC, id DESC LIMIT 30) latest
           ) recent ON TRUE
           ORDER BY m.name, m.id'''
    ).fetchall()
