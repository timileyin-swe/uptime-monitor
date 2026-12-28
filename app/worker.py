"""Background process: find due monitors, check them, save the results."""
import logging
import os
import signal
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
import psycopg

from app import db
from app.checker import check_url

log = logging.getLogger('worker')


def run_once(url, client, pool, allow_private=False):
    """Check every monitor that is due and return how many were checked."""
    with db.connect(url) as conn:
        due = db.claim_due(conn)
    # No connection or lock is held while waiting for slow websites.
    results = pool.map(
        lambda m: check_url(client, m['url'], m['timeout_seconds'], allow_private), due)
    for monitor, result in zip(due, results):
        with db.connect(url) as conn:
            db.record_result(conn, monitor['id'], result)
        log.info('monitor=%s ok=%s ms=%s error=%s',
                 monitor['id'], result.ok, result.response_ms, result.error)
    return len(due)


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(name)s %(message)s')
    logging.getLogger('httpx').setLevel(logging.WARNING)
    url = os.environ['DATABASE_URL']
    allow_private = os.getenv('ALLOW_PRIVATE_TARGETS', '').lower() == 'true'
    stop = threading.Event()
    for name in (signal.SIGINT, signal.SIGTERM):
        signal.signal(name, lambda *_: stop.set())

    db.create_schema(url)
    log.info('started')
    with httpx.Client(trust_env=False, headers={'User-Agent': 'uptime-monitor'}) as client, \
            ThreadPoolExecutor(max_workers=10) as pool:
        while not stop.is_set():
            try:
                checked = run_once(url, client, pool, allow_private)
            except psycopg.OperationalError:
                log.warning('database unavailable, retrying')
                checked = 0
            if not checked:
                stop.wait(2)
    log.info('stopped')


if __name__ == '__main__':
    main()
