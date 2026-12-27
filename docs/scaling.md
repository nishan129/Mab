# Scaling the game services

## Process topology

```mermaid
flowchart LR
  Browser --> LB[Load balancer]
  LB --> API1[FastAPI replica]
  LB --> API2[FastAPI replica]
  API1 <-->|Redis Pub/Sub| Redis[(Redis)]
  API2 <-->|Redis Pub/Sub| Redis
  API1 --> PG[(PostgreSQL)]
  API2 --> PG
  LW[Lottery worker replicas] -->|Redis lease and DB fence| Redis
  LW --> PG
  CW[Cricket worker replicas] -->|Postgres advisory leader lock| PG
  CW --> PG
  CW --> Provider[CricAPI]
```

Run at least one replica of each worker. Lottery worker replicas contend for a renewable Redis lease and advance a durable PostgreSQL fencing epoch; every state-changing transaction locks and checks that epoch. Cricket worker replicas use PostgreSQL session advisory locks and the same durable epoch checks. Settlement uses row locks and `skip_locked` as additional protection.

## Start the processes

Set the common environment on API and worker processes:

```text
ENVIRONMENT=production
DATABASE_URL=postgresql+psycopg://...
REDIS_URL=rediss://...
CRICKET_API_KEY=...
CRICKET_WORKER_INTERVAL_SECONDS=1800
LOTTERY_WORKER_INTERVAL_SECONDS=1
```

Start one or more API replicas:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Start worker replicas as separate supervised processes:

```powershell
.\.venv\Scripts\python.exe -m app.workers.lottery_worker
.\.venv\Scripts\python.exe -m app.workers.cricket_worker
```

Apply database changes before deploying new processes:

```powershell
.\.venv\Scripts\alembic.exe upgrade head
```

`ENABLE_BACKGROUND_CLOCK` is development-only and must remain false in production. The protected lottery cron route remains available as a fallback; it returns `leader_active` without ticking when a worker holds the lottery lock. Configure the caller with `LOTTERY_CRON_SECRET` and send it in `X-Cron-Secret` or a bearer authorization header. The manual cricket sync route requires an admin session.

## Environment variables

| Variable | Purpose |
| --- | --- |
| `ENVIRONMENT` | Set to `production` to require Redis for WebSocket fan-out and prohibit in-process clocks. |
| `REDIS_URL` | Required in production; used for WebSocket pub/sub, shared TTL caches, and worker metrics. |
| `DATABASE_URL` | PostgreSQL connection string shared by web and worker processes. |
| `DB_POOL_SIZE` | SQLAlchemy pool size per process; default 3. |
| `DB_MAX_OVERFLOW` | Maximum extra connections per process; default 2. |
| `DB_POOL_TIMEOUT` | Seconds to wait for a pooled connection; default 10. |
| `DB_POOL_RECYCLE` | Connection recycle interval in seconds; default 1800. |
| `DB_POOL_PRE_PING` | Validate pooled connections before use; default true. |
| `LOTTERY_WORKER_INTERVAL_SECONDS` | Scheduler cadence; default 1 second. |
| `CRICKET_WORKER_INTERVAL_SECONDS` | Default cricket worker cadence when provider response has no next interval; default 1800 seconds. |
| `CRICKET_API_KEY` | Enables provider-backed match refresh and verified-result settlement. |
| `LOTTERY_CRON_SECRET` | Optional protected cron fallback secret. |
| `ENABLE_BACKGROUND_CLOCK` | Local development only; production startup rejects it. |

Budget database connections across **all** API and worker processes: each process owns its own SQLAlchemy pool, and each worker also holds one leadership connection while it leads. Do not multiply the default pool values by worker count without checking the PostgreSQL connection limit.

## Caching and consistency

- Current lottery period snapshots are shared through Redis and written by the elected Lottery worker. API reads do not create or settle periods; they use a read-only PostgreSQL fallback when the snapshot is unavailable.
- Lottery history is cached for three seconds by game ID and requested limit.
- The Lottery worker refreshes current-period snapshots on creation, sealing, and settlement. History and trend retain their short shared cache behavior.
- Elo ratings are serialized into Redis when available and rebuilt on cache cold start or when sync detects a changed completed match. In-memory caching is the development fallback.
- Per-user data is not cached.
- If no period exists yet for the current window, the read endpoint returns a 503 `ERR_PERIOD_NOT_READY`. Start the lottery worker before routing viewer traffic.
- An expired but unsettled period is returned with status `SETTLING`; history includes only committed settled rows.

## Metrics and alerts

`GET /api/v1/lottery/metrics` emits Prometheus text. In production, worker gauges are shared through Redis. WebSocket connection count is local to the API replica serving that scrape, so scrape each replica separately.

Production scrapes of the API lottery metrics and WebSocket gateway metrics must send `X-Monitoring-Token`. Store the token in the scraper's secret store rather than in a checked-in scrape configuration.

The metrics include:

- `sat_lottery_tick_duration_seconds`
- `sat_lottery_settlement_lag_seconds`
- `sat_lottery_pending_bets`
- `sat_cricket_sync_duration_seconds`
- `sat_cricket_settlements_total`
- `sat_cricket_pending_bets`
- `sat_cricket_oldest_pending_age_seconds`
- `sat_websocket_connections`

Alert when lottery settlement lag exceeds 5 seconds, cricket pending bets exceed the expected provider/result window, oldest cricket pending age is unexpectedly high, worker tick/sync duration approaches its interval, or a production API has zero Redis connectivity. Also alert if either worker stops publishing metrics (the Redis metric keys expire after 90 seconds).

## Load test

The k6 script at `tests/load/lottery_scaling.js` simulates 500 viewers and 50 bet attempts per second. Point it at an isolated environment and use a funded test account; the bet scenario consumes wallet funds and increases turnover. Run the same script and duration against the baseline revision and the updated revision, saving the JSON summary each time:

```powershell
k6 run --summary-export baseline.json tests/load/lottery_scaling.js
k6 run --summary-export after.json tests/load/lottery_scaling.js
```

Required variables are `BASE_URL`, `LOTTERY_COOKIE`, and optionally `GAME_TYPE` and `BET_AMOUNT`. Compare `p(50)`, `p(95)`, `p(99)`, and `http_req_failed` from both summaries. Do not run the bet scenario against production accounts.
