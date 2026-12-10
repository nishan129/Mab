# Aviator local development

This guide runs the Aviator game against isolated local PostgreSQL and Redis services. The game uses its own `aviator_*` database tables, Redis keys, and `aviator:events` channel. Its wallet is a virtual Aviator wallet and does not use the shared wallet tables.

## Start local services

From the repository root:

```sh
docker compose -f docker-compose.aviator.yml up -d
```

Create or edit the root `.env` file (copy `.env.example` if needed) and set:

```dotenv
DATABASE_URL=postgresql+psycopg://sat:aviator-local-only@localhost:5432/sat
REDIS_URL=redis://localhost:6379/0
SECRET_KEY=replace-with-a-long-random-development-secret
AVIATOR_STARTING_BALANCE_MINOR=1000000
AVIATOR_HOUSE_EDGE=0.03
AVIATOR_GROWTH_RATE=0.1
```

`AVIATOR_STARTING_BALANCE_MINOR` is integer minor units (1000000 means ₹10,000). Generate a local secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Keep real credentials out of source control.

Apply migrations and start the API:

```sh
python -m alembic upgrade head
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --loop uvloop --http httptools --ws websockets --ws-per-message-deflate false
```

On Windows, where `uvloop` is unavailable, use `--loop asyncio`; `httptools` is optional and can be replaced with `--http h11`. The app’s existing lifespan starts the Redis-leased Aviator loop and its history stream writer. The existing app router already registers Aviator REST and WebSocket routes.

For the frontend, create `frontend/.env.local`:

```dotenv
VITE_API_URL=http://localhost:8000
VITE_WS_URL=ws://localhost:8000
```

Then run:

```sh
cd frontend
npm install
npm run dev
```

When the frontend and backend are hosted separately, set `VITE_API_URL` to the backend HTTPS origin and `VITE_WS_URL` to the backend WebSocket origin (`wss://...`). These are build-time frontend variables; rebuild the frontend after changing them. For example, the Aviator HTTP API should resolve to `https://<backend-host>/api/aviator/...`, and the socket to `wss://<backend-host>/ws/aviator`. Configure the backend’s CORS allowlist and auth cookie domain/secure settings for the frontend origin in your existing deployment configuration.

## Architecture

```text
Browser (React + Canvas; locally calculated multiplier)
  ├─ REST /api/aviator/* and WebSocket /ws/aviator
  ▼
FastAPI workers
  ├─ Redis Lua: wallet debit, bet/cancel/cashout, round state
  ├─ Redis pub/sub: aviator:events → each worker's local sockets
  ├─ Redis lease: one authoritative round scheduler
  └─ Redis stream: batched background projection
       ▼
     PostgreSQL aviator_wallets / aviator_round_history /
       aviator_bet_history / aviator_wallet_ledger
```

The server publishes the round start timestamp and growth rate, not multiplier ticks. Each client calculates `e^(K*t)` locally for a smooth display and potential payout. Redis remains authoritative for cashout: the Lua script uses Redis server time, recalculates the multiplier, checks the crash boundary, and credits the wallet atomically. The server reveals the committed crash point and seed only after the round crashes.

## Tests and measurements

Run unit tests with:

```sh
python -m pytest tests/aviator -q
```

The Lua integration tests require an isolated disposable Redis database 15. Set `AVIATOR_TEST_REDIS_URL=redis://localhost:6379/15`; the tests flush that database before and after running. Never point it at a shared or production Redis instance. They cover insufficient balance, idempotent bet and refund, concurrent cashout attempts, and cashout after crash.

For a 500-client cashout run, provide one unique short-lived WebSocket ticket per user, with an active bet on the selected panel for the chosen round:

```sh
python tests/aviator/load_test.py --ws-url wss://<backend-host>/ws/aviator --tickets-json tickets.json --round-id 123 --clients 500 --panel 1
```

The script prints response count, errors, and p50/p95/p99 action round-trip latency. It starts timing after each socket is connected and its state snapshot arrives; it measures client-observed action response time, not server-only processing time. The backend logs a warning when a bet/cancel/cashout handler exceeds 5 ms. The under-5-ms server and ~30-ms nearby-region targets must be measured against a running Redis/PostgreSQL deployment in the target region; they are not guaranteed by local code or this script.

## Aviator configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | required by app | PostgreSQL URL |
| `REDIS_URL` | app-defined | Redis URL for Aviator state, events, and websocket fanout |
| `AVIATOR_STARTING_BALANCE_MINOR` | `1000000` | Starting virtual wallet in integer minor units |
| `AVIATOR_HOUSE_EDGE` | `0.03` | Crash generator house edge, in `[0, 1)` |
| `AVIATOR_GROWTH_RATE` | `0.1` | Multiplier growth constant `K` per second |
| `AVIATOR_CLIENT_SEED` | `aviator-client-v1` | Public seed label used by the round generator |

The crash generator is deterministic for a server seed, client seed, and nonce, and caps crash points at `50.00x`.
