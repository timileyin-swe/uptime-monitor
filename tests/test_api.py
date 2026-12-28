import pytest
from fastapi.testclient import TestClient

from app import db
from app.api import create_app
from app.checker import Result


def test_create_list_and_delete(client, add):
    monitor_id = add(name='  Shop  ')
    monitor = client.get(f'/monitors/{monitor_id}').json()
    assert (monitor['name'], monitor['is_up'], monitor['interval_seconds']) == ('Shop', None, 60)
    assert client.get('/monitors').json() == [monitor]
    assert client.delete(f'/monitors/{monitor_id}').status_code == 204
    assert client.get(f'/monitors/{monitor_id}').status_code == 404


@pytest.mark.parametrize('changes', [
    {'name': ' '}, {'name': 'a\x00b'}, {'url': 'ftp://example.com'}, {'url': 'nonsense'},
    {'url': 'https://user:secret@example.com'}, {'interval_seconds': 5},
    {'timeout_seconds': 60}, {'unexpected': 1},
])
def test_invalid_monitors_are_rejected(client, changes):
    body = {'name': 'Example', 'url': 'https://example.com', **changes}
    assert client.post('/monitors', json=body).status_code == 422
    assert client.get('/monitors').json() == []


@pytest.mark.parametrize('headers', [{}, {'X-API-Key': 'wrong'}, {'X-API-Key': 'é'.encode()}])
def test_monitor_routes_need_the_key(url, headers):
    with TestClient(create_app(url, 'right')) as client:
        assert client.get('/monitors', headers=headers).status_code == 401
        assert client.post('/monitors', json={}, headers=headers).status_code == 401
        assert client.delete('/monitors/1', headers=headers).status_code == 401
        assert client.get('/health').json() == {'status': 'ok'}


def test_app_refuses_to_start_without_settings(monkeypatch):
    monkeypatch.delenv('API_KEY', raising=False)
    with pytest.raises(RuntimeError, match='API_KEY'):
        with TestClient(create_app('postgresql://unused.invalid/x')):
            pass


def test_summary_uses_successful_checks_for_speed(client, add, url):
    monitor_id = add()
    empty = client.get(f'/monitors/{monitor_id}/summary').json()
    assert empty == {'checks': 0, 'uptime_percent': None, 'average_ms': None, 'p95_ms': None}
    with db.connect(url) as conn:
        for ms in (100, 200, 300):
            db.record_result(conn, monitor_id, Result(True, 200, ms))
        db.record_result(conn, monitor_id, Result(False, 500, 9000, 'HTTP 500'))
    assert client.get(f'/monitors/{monitor_id}/summary').json() == {
        'checks': 4, 'uptime_percent': 75.0, 'average_ms': 200, 'p95_ms': 290}


def test_old_checks_fall_outside_the_summary(client, add, url):
    monitor_id = add()
    with db.connect(url) as conn:
        db.record_result(conn, monitor_id, Result(False, error='timed out'))
        conn.execute("UPDATE checks SET checked_at = now() - interval '2 days'")
        db.record_result(conn, monitor_id, Result(True, 200, 50))
    assert client.get(f'/monitors/{monitor_id}/summary?hours=24').json()['uptime_percent'] == 100
    assert client.get(f'/monitors/{monitor_id}/summary?hours=72').json()['uptime_percent'] == 50


def test_status_page_is_public_escapes_names_and_hides_urls(client, add, url):
    client.headers.pop('X-API-Key')
    assert 'No monitors yet' in client.get('/').text
    client.headers['X-API-Key'] = 'test-only-key'
    monitor_id = add(name='<script>alert(1)</script>', url='https://internal.example/')
    with db.connect(url) as conn:
        for _ in range(2):
            db.record_result(conn, monitor_id, Result(False, error='timed out'))
    client.headers.pop('X-API-Key')
    page = client.get('/').text
    assert '1 of 1 services down' in page
    assert '&lt;script&gt;' in page and '<script>' not in page
    assert 'internal.example' not in page
