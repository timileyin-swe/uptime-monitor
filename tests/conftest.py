import os

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import db
from app.api import create_app

KEY = 'test-only-key'


@pytest.fixture
def url():
    """A clean schema per test. Use a throwaway database: tables are dropped."""
    url = os.getenv('TEST_DATABASE_URL')
    if not url:
        pytest.fail('Set TEST_DATABASE_URL to a throwaway PostgreSQL database.')
    with psycopg.connect(url, prepare_threshold=None) as conn:
        conn.execute('DROP TABLE IF EXISTS incidents, checks, monitors')
    db.create_schema(url)
    return url


@pytest.fixture
def client(url):
    with TestClient(create_app(url, KEY), headers={'X-API-Key': KEY}) as client:
        yield client


@pytest.fixture
def add(client):
    def add(**changes):
        body = {'name': 'Example', 'url': 'https://example.com/', **changes}
        response = client.post('/monitors', json=body)
        assert response.status_code == 201, response.text
        return response.json()['id']
    return add
