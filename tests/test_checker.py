import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from app.checker import check_url, is_public_address


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/slow':
            time.sleep(2)
        self.send_response({'/error': 500, '/moved': 302}.get(self.path, 200))
        self.send_header('Content-Length', '0')
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture(scope='module')
def site():
    server = ThreadingHTTPServer(('127.0.0.1', 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f'http://127.0.0.1:{server.server_port}'
    server.shutdown()


@pytest.mark.parametrize('path, ok, code, error', [
    ('/', True, 200, None), ('/moved', True, 302, None), ('/error', False, 500, 'HTTP 500'),
])
def test_http_responses(site, path, ok, code, error):
    with httpx.Client() as client:
        result = check_url(client, site + path, 2, allow_private=True)
    assert (result.ok, result.status_code, result.error) == (ok, code, error)
    assert result.response_ms >= 0


def test_failures_become_results(site):
    with httpx.Client() as client:
        assert check_url(client, site + '/slow', 0.2, True).error == 'timed out'
        assert check_url(client, 'http://127.0.0.1:1', 3, True).error in (
            'connection failed', 'timed out')
        assert check_url(client, 'http://no-such-host.invalid', 2).error == 'host not found'


def test_internal_addresses_are_blocked_by_default(site):
    with httpx.Client() as client:
        assert check_url(client, site, 2).error == 'blocked address'


@pytest.mark.parametrize('address, public', [
    ('8.8.8.8', True), ('2606:4700:4700::1111', True), ('127.0.0.1', False),
    ('10.0.0.5', False), ('169.254.169.254', False), ('::1', False),
    ('::ffff:127.0.0.1', False), ('224.0.0.1', False),
])
def test_public_address_rule(address, public):
    assert is_public_address(address) is public
