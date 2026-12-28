# Uptime Monitor

[![CI](https://github.com/timileyin-swe/uptime-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/timileyin-swe/uptime-monitor/actions/workflows/ci.yml)

Checks websites on a schedule, records how fast they respond, and opens an incident
when one goes down. It has an HTTP API, a background worker and a public status page.

Built with Python 3.12, FastAPI, PostgreSQL and Docker.

## Run it

With Docker installed, in PowerShell:

```powershell
$env:API_KEY = "choose-a-long-random-key"
docker compose up --build
```

Open http://localhost:8000 for the status page and http://localhost:8000/docs for the
API. In `/docs`, choose **Authorize**, paste the key, then add a site with `POST /monitors`:

```json
{"name": "GitHub", "url": "https://github.com", "interval_seconds": 60}
```

The first result appears on the status page within a few seconds.

## How it works

```mermaid
flowchart LR
    You -->|API key| API
    Visitor -->|status page| API
    API <--> DB[(PostgreSQL)]
    Worker <--> DB
    Worker -->|timed request| Sites[Websites]
```

The API never checks websites itself, so a slow site cannot slow the API down.

| Decision | Reason |
| --- | --- |
| Workers claim monitors with `FOR UPDATE SKIP LOCKED` | Several workers can run without checking the same site twice |
| The next check is scheduled before the current one runs | If a worker crashes, one check is missed instead of repeated forever |
| No database connection is held during a web request | Slow sites do not tie up connections or locks |
| Two failures in a row open an incident | One network blip is not reported as an outage |
| A partial unique index allows one open incident per monitor | The database enforces the rule even if the code has a bug |
| Private and internal addresses are refused | The service cannot be used to probe the network it runs in |

## API

Every `/monitors` route needs the `X-API-Key` header.

| Request | Purpose |
| --- | --- |
| `POST /monitors` | Add a site |
| `GET /monitors`, `GET /monitors/{id}` | View sites and their current state |
| `DELETE /monitors/{id}` | Remove a site and its history |
| `GET /monitors/{id}/checks` | Latest checks |
| `GET /monitors/{id}/summary?hours=24` | Uptime, average and 95th percentile response time |
| `GET /monitors/{id}/incidents` | Outages with start and end times |
| `GET /health` | Confirms the API can reach the database |

## Test it

The tests need a throwaway PostgreSQL database, because they drop its tables.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
$env:TEST_DATABASE_URL = "postgresql://postgres:postgres@localhost:5432/uptime_test"
.\.venv\Scripts\python.exe -m pytest -q
```

GitHub Actions runs the tests on PostgreSQL 17. It also builds the containers, starts
the whole system and waits for the worker to report a site as up.

## Settings

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | PostgreSQL connection URL |
| `API_KEY` | Secret for the `/monitors` routes |
| `ALLOW_PRIVATE_TARGETS` | `true` permits internal addresses. For local testing only |

## Limits

- It checks from one location, so a network problem there looks like an outage.
- Uptime is the share of checks that passed, not exact minutes of downtime.
- Redirects count as up and are not followed.
- The address check and the request look up the host separately, so a hostile DNS
  server could still change its answer in between.
- There are no alerts yet, and old checks are not deleted automatically.

Development used AI assistance.

## License

[MIT](LICENSE)
