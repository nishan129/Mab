# Phase 1B staging latency baseline

## Safety and repeatability

Run only against an explicitly authorized staging environment. Do not aim these scripts at production. Record the git commit, UTC start/end, region, API/worker instance sizes and counts, database and Redis plans, active connected-user count, test duration, and load profile alongside each result. Save raw k6 summaries and Render logs outside the repository; redact cookies, tokens, URLs containing credentials, and user identifiers before sharing. Use a fresh staging snapshot or disposable test accounts for any script that places bets.

### REST

The existing `tests/load/readonly_10k.js` exercises the frontend and read-only API paths, ramping to 10,000 virtual users. From a staging operator shell with k6 installed:

```powershell
$env:FRONTEND_BASE_URL = 'https://<staging-frontend>'
$env:API_BASE_URL = 'https://<staging-api>'
k6 run --summary-trend-stats 'avg,min,med,max,p(50),p(95),p(99)' --summary-export .\rest-summary.json .\tests\load\readonly_10k.js
```

The existing `tests/load/lottery_scaling.js` is a mutating scenario (500 viewers and 50 lottery bet requests/second for one minute); use only staging test accounts and funds:

```powershell
$env:BASE_URL = 'https://<staging-api>'
$env:LOTTERY_COOKIE = '<staging test-account cookie>'
k6 run --summary-trend-stats 'avg,min,med,max,p(50),p(95),p(99)' --summary-export .\lottery-summary.json .\tests\load\lottery_scaling.js
```

Keep each k6 output's `http_req_duration` p50/p95/p99 and error rate. Separate frontend and API route tags when comparing results. Do not include `/health` as the only representative REST request; retain the history, matches, and lottery paths already exercised.

### Aviator Redis actions and the 35 ms target

The target is **p95 below 35 ms for the server-side Aviator action's Redis operation boundary**, measured from immediately before the Redis Lua action call through receipt/decoding of its Redis result. It excludes browser-to-API/WSS network time, TLS, authentication, application request parsing, SQL projection, and event delivery. Report the full WebSocket action acknowledgement RTT separately as a user-facing end-to-end measure; it is not the 35 ms Redis-action SLO. Report p50, p95, and p99, with p95 as the acceptance percentile.

The existing `tests/aviator/load_test.py` measures WebSocket cashout acknowledgement RTT for up to 500 clients with existing active bets. It does not isolate the Redis Lua duration, does not cover bet/cancel, and does not measure reconnect or fan-out. `scripts/benchmark_aviator_actions.py` exercises the legacy PostgreSQL-backed path and is not a Redis hot-path measurement. Current application logs only report slow Aviator actions above thresholds; they are not a complete sample distribution. Therefore a defensible Redis-action p50/p95/p99 baseline for bet, cancel, and cashout cannot be produced from the current scripts without additional instrumentation or a dedicated Redis benchmark. Do not interpret a full HTTP or WSS round trip as Redis action latency.

For comparable later measurements, run the Redis-action probe from the same region and network as the staging API, using only isolated staging Redis data and synthetic accounts; warm the Lua scripts first, then collect at least 500 samples per action at concurrency 20 while 500 staging WebSocket clients are connected. Record Redis server/client versions and latency alongside the results. Confirm the staging Redis supports the isolated database/keyspace required by the probe before running it; never flush a shared database.

### WebSocket, fan-out, and workers

The Aviator load script reports action acknowledgement p50/p95/p99 with 500 client tickets and active bets. Use short-lived staging tickets and existing staging test bets only. It does not report connect/reconnect or per-subscriber event fan-out. No current repository load script measures those boundaries. Record WebSocket connection time (connect start to accepted connection), reconnect recovery time (disconnect to reconnect plus initial state snapshot), and fan-out delay (server publish timestamp to receipt at each subscriber) separately in a later instrumented staging run; collect p50/p95/p99 under the same 500-connection load. Do not infer fan-out time from action acknowledgement.

Worker timing is emitted in existing logs (`lottery` tick duration and cricket sync duration) and Redis metrics. Capture at least 30 lottery ticks and 5 cricket sync attempts, preserving the same service size and provider conditions; compute p50/p95/p99 from duration samples and note skipped ticks, leadership wait, provider failures, and settlements. Cricket's configured interval is at least 30 seconds in the worker, so plan adequate staging observation time. The existing Cricket worker currently references `text()` without importing it; this pre-existing defect can prevent its sync loop from running and must be resolved in a separately authorized phase before treating its timing as operationally representative.

## Results record

No staging target or staging credentials were available in the repository/workspace, and load tests were not run. Fill in this record when an authorized staging environment is available:

| Measurement | Load/profile | p50 | p95 | p99 | Errors/notes |
| --- | --- | ---: | ---: | ---: | --- |
| REST read-only | 10,000 VU ramp | — | — | — | Not run |
| REST lottery | 500 viewers + 50 bets/s | — | — | — | Not run |
| Aviator Redis bet | 20 concurrent, 500 samples | — | — | — | Probe needed |
| Aviator Redis cancel | 20 concurrent, 500 samples | — | — | — | Probe needed |
| Aviator Redis cashout | 20 concurrent, 500 samples | — | — | — | Probe needed |
| WSS connect/reconnect | 500 clients | — | — | — | Instrumentation needed |
| Event fan-out | 500 subscribers | — | — | — | Instrumentation needed |
| Lottery worker tick | 30 ticks | — | — | — | Not run |
| Cricket worker sync | 5 attempts | — | — | — | Existing import defect |
