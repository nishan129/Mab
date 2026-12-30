# Phase 7: staging load, failure, and recovery verification

## Safety gate and execution status

All Phase 7 traffic must run against staging. The new k6 and Python probes require all of:

- `PHASE7_TARGET_ENV=staging`
- `PHASE7_STAGING_CONFIRM=ONLY-STAGING`
- `STAGING_ALLOWED_HOSTS` containing the exact API, frontend, and/or gateway hostnames used
- staging test accounts supplied from a local, untracked JSON file

The probes reject hosts outside that allowlist and hostnames with production/live labels.
Never place credentials in source control or k6 output. Pre-provision enough unique, low-
balance staging users; do not use real-user cookies or production data. The tests mutate
staging bet state. Stop on unexpected wallet movement, sustained error growth, service
restart loops, database pool saturation, or any request reaching an unrecognized host.

No staging URL, staging account file, Render access, or staging Redis/Postgres control was
available in this workspace. **No load or failure drill was run.** Measurements below are
therefore blank; no concurrent-user capacity is claimed.

## Repeatable load scenarios

Set the common safety variables in a staging operator shell. Hostnames below are examples;
replace them with the actual staging values:

```powershell
$env:PHASE7_TARGET_ENV = 'staging'
$env:PHASE7_STAGING_CONFIRM = 'ONLY-STAGING'
$env:STAGING_ALLOWED_HOSTS = 'api-staging.example.net,ws-staging.example.net,app-staging.example.net'
$env:API_BASE_URL = 'https://api-staging.example.net'
$env:WS_BASE_URL = 'wss://ws-staging.example.net'
$env:STAGING_TEST_USERS_FILE = 'C:\staging-private\phase7-users.json'
```

The user file is an array of pre-created staging-only accounts, for example:

```json
[{"phone":"<staging-test-phone>","pwd":"<staging-test-password>"}]
```

Do not check it in. Use unique accounts per concurrent VU except for the explicit same-user
connection-limit probe.

### REST throughput

`tests/load/phase7_rest.js` runs separate constant-VU scenarios for login, wallet read,
lottery bet, and cricket bet. It prints request p50/p95/p99, route trends, and error rates.
Lottery and cricket bets use unique idempotency keys and staging-only account balances.
Configure an open staging match and team before starting:

```powershell
$env:PHASE7_VUS = '2'
$env:PHASE7_DURATION = '2m'
$env:CRICKET_MATCH_ID = '<open-staging-match-id>'
$env:CRICKET_TEST_TEAM = '<valid-staging-team>'
$env:CRICKET_TEST_STAKE = '50'
k6 run --summary-trend-stats 'avg,min,med,max,p(50),p(95),p(99)' .\tests\load\phase7_rest.js
```

The script requires at least four distinct test users per VU, since the four scenarios run
at the same time. Reconcile and reset those staging accounts after the run using the
approved staging data procedure; the script does not delete bets or alter balances.

### Gateway connections, fan-out, reconnect, slow clients, and limits

`tests/load/phase7_ws.py` logs in each test account, obtains a one-use ticket for every
connection (including reconnect), then connects to the generic gateway `/ws` endpoint.
It reports ticket p50/p95/p99, connection p50/p95/p99, reconnect recovery p50/p95/p99,
message receipts, rejects, and errors. In fan-out and slow-client modes it polls the
existing lottery current-period endpoint so a period transition can produce a real
broadcast. Allow at least one period boundary for a `LOTTERY_RESULT` event.

```powershell
# Concurrent connections and natural event fan-out
python .\tests\load\phase7_ws.py --mode fanout --clients 50 --duration 90

# All clients close together, fetch new tickets, and reconnect together
python .\tests\load\phase7_ws.py --mode reconnect --clients 50

# Five slow readers with fast controls; a lottery period boundary drives messages
python .\tests\load\phase7_ws.py --mode slow --clients 20 --slow-clients 5 --duration 90

# Probe the configured per-user connection cap (default is five)
python .\tests\load\phase7_ws.py --mode limits --clients 6 --same-user --duration 15

# Probe process cap after temporarily setting one staging gateway to 50 connections
python .\tests\load\phase7_ws.py --mode limits --clients 51 --duration 15
```

For the process-cap case, run exactly one gateway replica with
`WS_MAX_CONNECTIONS_PER_PROCESS=50`, verify the rejected connection is at the cap, then
restore the staging replica count and limit. For the per-user case, keep the process cap
above the probe size. Do not run both limit probes simultaneously. The slow mode leaves
the selected sockets unread after the initial snapshot; server logs and
`sat_websocket_slow_client_disconnects_total` show slow-client handling. If the test
doesn't emit enough broadcasts to fill a queue, it proves isolation under light fan-out
only; do not call that a saturated-queue test.

### Aviator actions and the agreed `<35 ms` measurement

`tests/load/phase7_aviator.js` issues one action per unique account concurrently. Run each
action separately. For cancel and cashout, `AVIATOR_PREPARE_ACTION=true` places a staging
virtual bet in a suitable round first; cashout waits for that round to enter `RUNNING`.
Use low-stake staging test accounts and stop if an action wave spills into an unintended
round.

The teardown metrics scrape requires `PHASE7_METRICS_TOKEN` from the authorized staging
secret store. The runner sends it as `X-Monitoring-Token`; do not put its value in the
script or source control.

```powershell
$env:PHASE7_VUS = '20'
$env:AVIATOR_TEST_AMOUNT = '1'
$env:AVIATOR_ACTION = 'bet'
k6 run --summary-trend-stats 'avg,min,med,max,p(50),p(95),p(99)' .\tests\load\phase7_aviator.js

$env:AVIATOR_ACTION = 'cancel'
$env:AVIATOR_PREPARE_ACTION = 'true'
k6 run --summary-trend-stats 'avg,min,med,max,p(50),p(95),p(99)' .\tests\load\phase7_aviator.js

$env:AVIATOR_ACTION = 'cashout'
k6 run --summary-trend-stats 'avg,min,med,max,p(50),p(95),p(99)' .\tests\load\phase7_aviator.js
```

The accepted `<35 ms` boundary is p95 from immediately before the Redis Lua action through
response decoding; HTTP/WSS RTT is reported separately. This phase adds a process-local,
20,000-sample rolling window for bet/cancel/cashout and exports `p50`, `p95`, `p99`, sample
count, and total observations on the existing API metrics endpoint. Recording uses local
memory after the Lua call and adds no Redis request to the action path. The k6 teardown
scrapes the endpoint repeatedly and prints metrics grouped by process `instance`; ensure
every staging API process appears in the output. If the total-observations value is higher
than the rolling sample count, the distribution covers only the latest 20,000 samples.
The direct Python benchmark in `scripts/benchmark_aviator_actions.py` still measures the
legacy database path and is not the Phase 7 Redis hot-path benchmark.

### Existing load probes

`tests/load/lottery_scaling.js`, `tests/load/readonly_10k.js`, and
`tests/aviator/load_test.py` now use the same staging target gate. The former mutates
lottery bets; the latter is a WebSocket acknowledgement probe for existing active bets.
They are repeatable but do not replace the action, ticket, fan-out, reconnect, or REST
scenarios above. The old 10k filename is not evidence that 10,000 users were measured.

## Failure and recovery runbooks

Run one drill at a time on staging. Record UTC start/end, commit, Render instance count and
sizes, database/Redis plans, test user IDs, and service logs. Stop the drill if unrelated
staging traffic appears. Do not use a production dashboard/service identifier in any step.

### Redis restart or outage

1. Confirm the staging API, WS gateway, Aviator worker, projection consumer, and Redis
   dashboard identify the same staging environment. Record the current Redis round, leader
   epoch, stream length/pending count, and projection lag.
2. Through the staging Redis provider controls, restart that Redis service only; do not run
   `FLUSHDB`, `FLUSHALL`, or delete Aviator keys. Keep the API/worker/gateway services up.
3. Attempt one staging Aviator action: it must not be accepted unless Redis executes its
   Lua action. Check gateway readiness/reconnect logs and verify clients receive a fresh
   snapshot after reconnect.
4. Wait for the projection consumer to reconnect, drain pending entries, and check stream
   lag and `python -m app.services.aviator_reconciliation` output. Preserve Redis/Postgres
   diagnostics if Redis persistence lost acknowledged events; do not repair balances in
   this phase.

### Aviator engine leader killed mid-round

1. Run two staging Aviator worker instances (same Redis/Postgres, `AVIATOR_ENGINE_MODE=worker`)
   so one can be standby; the checked-in Render production count remains one.
2. Record `aviator:round:current`, `aviator:leader`, `aviator:leader:epoch`, and the
   projection epoch. Identify the lease holder from worker logs, then stop that staging
   worker through Render while the round is `BETTING` or `RUNNING`.
3. Confirm the other worker waits for the old lease to expire, acquires a higher epoch,
   resumes the same round from Redis timestamps, and emits no duplicate transition. Confirm
   connected clients resync through the existing snapshot path.
4. Repeat once in each phase; stop if the epoch does not increase or a transition repeats.

### Lottery or cricket worker killed mid-settlement

1. In staging, run two copies of the relevant worker with the existing advisory lock and
   epoch enforcement enabled. Record period/match ID, epoch, and wallet ledger balances.
2. Stop the current leader after the settlement transaction begins (use staging logs and a
   controlled test period/match); wait for the second copy to acquire the lock and epoch.
3. Verify exactly one settled row and one ledger application for that logical settlement,
   no stale worker commit, and an advancing epoch. Run the relevant read-only reconciliation.
4. Do not kill a production worker or manually edit the settlement/ledger rows.

### PostgreSQL restart/failover

1. Confirm a current staging backup and note active settlement/outbox work. Pause load probes
   and leave only staging API/workers running.
2. Use the provider's staging-only restart/failover control; do not change `DATABASE_URL` to
   production or restore over the current staging database.
3. Observe SQLAlchemy pool checkout/timeout metrics, readiness, worker logs, and Sentry.
   API requests may fail while PostgreSQL is unavailable. Lottery, cricket, and outbox worker
   iterations retry DB/provider failures with capped exponential backoff from 1 to 60 seconds;
   the delay resets after a successful iteration. Projection leaves Redis entries pending on
   DB errors. Confirm any process that exits is restarted by Render.
4. After `/readyz` returns ready, verify epoch, ledger, and outbox state, then rerun read-only
   reconciliation. Record the actual outage and recovery interval.

Redis publish failures are retried per event with bounded exponential delay and are marked
failed after the configured attempt limit. Measure observed recovery and pending age; do not
delete failed rows during the drill.

### Outbox relay outage

1. Record `outbox_backlog_size`, `outbox_oldest_pending_age_seconds`, failed count, and one
   pending staging event.
2. Stop only the staging relay for a measured interval; continue generating a small number
   of idempotent staging events.
3. Restart the relay. Confirm backlog decreases to zero, each event ID is accepted by the
   client deduper once, and poison/failed entries remain visible for operator review.
4. Never delete or mark outbox records sent to make a dashboard green.

### Missed lottery tick

1. Confirm the staging owner is `render` and Render Cron is the sole active caller.
2. For one scheduled minute only, gate the staging Cron invocation off using its staging
   service control; leave the protected endpoint and Vercel production schedule alone.
3. At the next staging run, verify the overdue period is found by the existing due-period
   scan, settles once, and no elapsed issue is skipped. Compare issue IDs and ledger keys.

## Observability dashboard and alert rules

Scrape the API `/api/v1/lottery/metrics` and gateway `/metrics`; collect Render's per-service
CPU, memory, instance count/restarts, and database connection graphs alongside them. Worker
gauges are published to Redis with a 90-second TTL and appear through the API metrics
endpoint. The API/gateway DB pool gauges and Aviator action/fan-out distributions are
process-local; record their `instance` labels and scrape every live API/gateway instance.
WebSocket fan-out lag is measured from internal Redis publish timestamp to subscriber
handling/local queue insertion; it is not a client delivery RTT. Wall-clock skew between
instances can affect the cross-process lag gauge slightly. Client-side connect/reconnect
and event receipt times come from the Python probe.

| Signal / rule | Query or threshold | Severity | Owner |
| --- | --- | --- | --- |
| DB pool saturation | `sat_db_pool_saturation_ratio > 0.80` for 5m; page at `>0.95` for 2m | SEV2 / SEV1 | Database Operations on-call |
| Redis availability | `sat_redis_available == 0` for 30s or `/readyz` fails | SEV1 | Platform on-call |
| Aviator projection lag | `sat_projection_lag_ms > 30000` warning; `>60000` critical/fail-closed | SEV2 / SEV1 | Game Operations on-call |
| Projection pending | pending entries remain above 0 and oldest age exceeds 5s for 2m; page over 60s | SEV2 / SEV1 | Game Operations on-call |
| Outbox backlog | backlog grows for 5m or oldest age exceeds 60s; any failed event pages | SEV2 / SEV1 | Realtime Operations on-call |
| Settlement lag | lottery lag above 10s for 3m; cricket pending age above 1h | SEV2 | Game Operations on-call |
| WebSocket reconnect/limits | connection/disconnection rate exceeds 20% for 5m or slow/limit rejects rise outside test | SEV2 | Realtime Operations on-call |
| Leadership/epoch churn | more than 2 epoch acquisitions/minute or any stale-epoch abort in steady state | SEV2 / SEV1 | Game Operations on-call |
| Aviator action latency | `sat_aviator_action_duration_ms_p95 > 35` for 2m | SEV1 | Game Operations on-call |
| HTTP 5xx | per-service 5xx rate above 1% for 5m | SEV2 | API Platform on-call |
| Service resource saturation | CPU >80% or memory >85% for 10m, using Render service metrics | SEV2 | Platform on-call |

The numerical warning/error thresholds other than the agreed Aviator `<35 ms` p95 are
initial operational alert suggestions, not previously accepted SLOs. Confirm them with
the service owners before wiring notifications. DB pool, worker lag, outbox, epoch, and
action gauges exist in code; 5xx and CPU/memory use Render service metrics/logs. Redis
availability uses readiness and the gateway/API gauges. Reconnect and slow-client counters
are per-process counters. Alert delivery, Sentry, and dashboard wiring require staging
Render/Sentry access and were not verified here.

## Staging backup/PITR restore drill

1. Record the provider's latest recoverable backup/PITR timestamp and the drill start time.
   Create a staging restore into a **new isolated database**, never over the current
   staging database. Keep workers, cron, and settlement callers disabled for the restored
   copy until checks finish.
2. Point an isolated staging API/worker deployment at the restored database. Record restore
   request time, database-ready time, migration head, and first successful `/readyz`; the
   elapsed interval from drill start to ready is observed RTO for this drill.
3. Compare the latest committed settlement/outbox timestamps before the restore point with
   the restored copy. The gap between latest acknowledged write and latest recovered write
   is observed RPO. Do not substitute backup schedule or plan documentation for measured
   timestamps.
4. Keep the isolated copy read-only for verification. Run wallet reconciliation and
   `python -m app.services.aviator_reconciliation`; check leadership epoch, projected event
   markers, ledger uniqueness, and migration head. Record every mismatch.
5. Only after evidence is saved, remove the isolated restored copy using the provider's
   staging cleanup process. Never promote it or overwrite the original database as part of
   this drill.

No backup restore was run in this workspace; actual RPO and RTO are **not established**.

## Capacity report and current results

The only numeric application target supplied by the prior plan is Aviator Redis action p95
below 35 ms. No REST p95, fan-out p95, error-rate, or concurrency acceptance values were
specified. The runners report distributions and errors so the owner can compare them to the
staging service's approved budgets; do not infer a new product SLO from these scripts.

| Scenario | Load attempted | p50 / p95 / p99 | Errors | CPU / memory / DB pool | Result |
| --- | --- | --- | --- | --- | --- |
| Generic gateway connect/fan-out | None | — | — | — | Not run; no staging endpoint |
| Ticket-inclusive reconnect storm | None | — | — | — | Not run; no staging endpoint |
| REST login/wallet/lottery/cricket | None | — | — | — | Not run; no staging test accounts |
| Aviator bet | None | — | — | — | `<35 ms` not measured |
| Aviator cancel | None | — | — | — | `<35 ms` not measured |
| Aviator cashout | None | — | — | — | `<35 ms` not measured |
| Slow client / connection caps | None | — | — | — | Not run |
| Failure/recovery/PITR drills | None | — | — | — | Not run; no staging controls |

No capacity claim (including 10,000 or 100,000 concurrent users) is made. The first
bottleneck is **undetermined** because no staging load was executed. No index or query
change was proposed or made; there is no query-plan evidence to support one. Fill this
table from the saved k6/Python output and Render per-service resource graphs after each
staging run.
