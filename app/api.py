"""HTTP API for managing monitors, plus a public status page."""
import os
import secrets
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Query
from fastapi.responses import HTMLResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

from app import db
from app.status_page import render

MonitorId = Annotated[int, Path(gt=0, le=2_147_483_647)]


class NewMonitor(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80, pattern=r'^[^\x00]*$')
    url: HttpUrl
    interval_seconds: int = Field(default=60, ge=30, le=86_400)
    timeout_seconds: int = Field(default=5, ge=1, le=10)

    @field_validator('url')
    @classmethod
    def no_credentials(cls, url):
        if url.username or url.password:
            raise ValueError('URL must not contain a username or password')
        return url


class Monitor(BaseModel):
    id: int
    name: str
    url: str
    interval_seconds: int
    timeout_seconds: int
    is_up: bool | None
    next_check_at: datetime
    created_at: datetime


class Check(BaseModel):
    checked_at: datetime
    ok: bool
    status_code: int | None
    response_ms: int | None
    error: str | None


class Incident(BaseModel):
    id: int
    started_at: datetime
    resolved_at: datetime | None


class Summary(BaseModel):
    checks: int
    uptime_percent: float | None
    average_ms: int | None
    p95_ms: int | None


def create_app(database_url=None, api_key=None):
    database_url = database_url or os.getenv('DATABASE_URL')
    api_key = api_key or os.getenv('API_KEY')

    @asynccontextmanager
    async def lifespan(_):
        if not database_url or not api_key:
            raise RuntimeError('Set DATABASE_URL and API_KEY.')
        db.create_schema(database_url)
        yield

    header = APIKeyHeader(name='X-API-Key', auto_error=False)

    def require_key(supplied: Annotated[str | None, Depends(header)]):
        if not secrets.compare_digest((supplied or '').encode(), api_key.encode()):
            raise HTTPException(401, 'Missing or invalid API key')

    def connection():
        with db.connect(database_url) as conn:
            yield conn

    # Function scope commits before the response is sent, so a client that
    # gets 201 can rely on the row being there.
    Conn = Annotated[psycopg.Connection, Depends(connection, scope='function')]

    def existing(monitor_id: MonitorId, conn: Conn):
        row = conn.execute('SELECT * FROM monitors WHERE id = %s', (monitor_id,)).fetchone()
        if row is None:
            raise HTTPException(404, 'Monitor not found')
        return row

    Existing = Annotated[dict, Depends(existing)]
    app = FastAPI(title='Uptime Monitor', version='1.0.0', lifespan=lifespan)
    monitors = APIRouter(prefix='/monitors', tags=['monitors'],
                         dependencies=[Depends(require_key)])

    @monitors.post('', response_model=Monitor, status_code=201)
    def add_monitor(new: NewMonitor, conn: Conn):
        return conn.execute(
            '''INSERT INTO monitors (name, url, interval_seconds, timeout_seconds)
               VALUES (%s, %s, %s, %s) RETURNING *''',
            (new.name, str(new.url), new.interval_seconds, new.timeout_seconds),
        ).fetchone()

    @monitors.get('', response_model=list[Monitor])
    def list_monitors(conn: Conn):
        return conn.execute('SELECT * FROM monitors ORDER BY id').fetchall()

    @monitors.get('/{monitor_id}', response_model=Monitor)
    def get_monitor(monitor: Existing):
        return monitor

    @monitors.delete('/{monitor_id}', status_code=204)
    def delete_monitor(monitor: Existing, conn: Conn):
        conn.execute('DELETE FROM monitors WHERE id = %s', (monitor['id'],))

    @monitors.get('/{monitor_id}/checks', response_model=list[Check])
    def list_checks(monitor: Existing, conn: Conn,
                    limit: Annotated[int, Query(ge=1, le=500)] = 50):
        return conn.execute(
            '''SELECT * FROM checks WHERE monitor_id = %s
               ORDER BY checked_at DESC, id DESC LIMIT %s''', (monitor['id'], limit)
        ).fetchall()

    @monitors.get('/{monitor_id}/incidents', response_model=list[Incident])
    def list_incidents(monitor: Existing, conn: Conn):
        return conn.execute(
            '''SELECT * FROM incidents WHERE monitor_id = %s
               ORDER BY started_at DESC LIMIT 100''', (monitor['id'],)
        ).fetchall()

    @monitors.get('/{monitor_id}/summary', response_model=Summary)
    def get_summary(monitor: Existing, conn: Conn,
                    hours: Annotated[int, Query(ge=1, le=720)] = 24):
        return db.summary(conn, monitor['id'], hours)

    app.include_router(monitors)

    @app.get('/health')
    def health():
        try:
            with db.connect(database_url) as conn:
                conn.execute('SELECT 1 FROM monitors LIMIT 1')
        except psycopg.Error:
            raise HTTPException(503, 'Database unavailable') from None
        return {'status': 'ok'}

    @app.get('/', response_class=HTMLResponse, include_in_schema=False)
    def status_page(conn: Conn):
        return render(db.status_rows(conn))

    return app


app = create_app()
