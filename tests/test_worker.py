from concurrent.futures import ThreadPoolExecutor

import httpx

from app import db, worker
from app.checker import Result

UP, DOWN = Result(True, 200, 40), Result(False, error='timed out')


def record(url, monitor_id, *results):
    for result in results:
        with db.connect(url) as conn:
            db.record_result(conn, monitor_id, result)


def test_one_failure_is_not_an_outage(client, add, url):
    monitor_id = add()
    record(url, monitor_id, UP, DOWN)
    assert client.get(f'/monitors/{monitor_id}').json()['is_up'] is True
    assert client.get(f'/monitors/{monitor_id}/incidents').json() == []


def test_incident_opens_once_and_resolves(client, add, url):
    monitor_id = add()
    record(url, monitor_id, UP, DOWN, DOWN, DOWN)
    assert client.get(f'/monitors/{monitor_id}').json()['is_up'] is False
    [incident] = client.get(f'/monitors/{monitor_id}/incidents').json()
    checks = client.get(f'/monitors/{monitor_id}/checks').json()
    assert incident['resolved_at'] is None
    assert incident['started_at'] == checks[2]['checked_at']  # the first failure
    record(url, monitor_id, UP)
    [incident] = client.get(f'/monitors/{monitor_id}/incidents').json()
    assert incident['resolved_at'] is not None
    record(url, monitor_id, DOWN, DOWN)
    assert len(client.get(f'/monitors/{monitor_id}/incidents').json()) == 2


def test_claimed_monitor_is_not_due_again(add, url):
    monitor_id = add()
    with db.connect(url) as conn:
        assert [m['id'] for m in db.claim_due(conn)] == [monitor_id]
    with db.connect(url) as conn:
        assert db.claim_due(conn) == []


def test_two_workers_claim_different_monitors(add, url):
    ids = {add(name=str(n)) for n in range(4)}
    with db.connect(url) as first:
        one = {m['id'] for m in db.claim_due(first, limit=2)}
        with db.connect(url) as second:  # first has not committed yet
            two = {m['id'] for m in db.claim_due(second, limit=4)}
    assert len(one) == 2 and one | two == ids and not one & two


def test_result_for_a_deleted_monitor_is_ignored(client, add, url):
    monitor_id = add()
    client.delete(f'/monitors/{monitor_id}')
    record(url, monitor_id, UP)
    with db.connect(url) as conn:
        assert conn.execute('SELECT COUNT(*) AS n FROM checks').fetchone()['n'] == 0


def test_run_once_checks_and_saves(client, add, url, monkeypatch):
    good, bad = add(url='https://good.example'), add(url='https://bad.example')
    monkeypatch.setattr(worker, 'check_url', lambda c, target, *_: UP if 'good' in target else DOWN)
    with httpx.Client() as http, ThreadPoolExecutor() as pool:
        assert worker.run_once(url, http, pool) == 2
        assert worker.run_once(url, http, pool) == 0
    assert client.get(f'/monitors/{good}/checks').json()[0]['response_ms'] == 40
    assert client.get(f'/monitors/{bad}/checks').json()[0]['error'] == 'timed out'
