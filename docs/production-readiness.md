# Production readiness for 10,000 concurrent users

## PostgreSQL connection budget

The local sat_test server reported max_connections=100, superuser_reserved_connections=3,
reserved_connections=0 and 9 current connections at the time of inspection. The Render
PostgreSQL connection limit and other consumers are unverified. The plan below requires
at least 100 server connections, at least 97 ordinary connections, and the stated
deployment overlap limit. Verify the actual database limits and external consumers before
applying scale changes.

```sql
SHOW max_connections;
SHOW superuser_reserved_connections;
SELECT current_setting('reserved_connections', true);
SELECT application_name, state, count(*) FROM pg_stat_activity
GROUP BY application_name, state ORDER BY count(*) DESC;
```

The Docker API command and the gateway's explicit Uvicorn command each start one
process per instance. Every process has its own SQLAlchemy pool. Its hard maximum is
DB_POOL_SIZE + DB_MAX_OVERFLOW. The API issues a DB-backed ticket and the gateway
revalidates each ticket against PostgreSQL; long-lived generic sockets release the
validation session after the handshake. The Lottery leader uses Redis for its lease;
Cricket keeps one dedicated advisory-lock connection while doing work through another
session. The pool ceiling includes all checked-out sessions.

| Service | Current instances | Proposed instances | Pool size | Overflow | Current max | Proposed max |
|---|---:|---:|---:|---:|---:|---:|
| API | 2 | 3 | 3 | 1 | 8 | 12 |
| Generic WS gateway | 2 | 8 | 2 | 0 | 4 | 16 |
| Lottery worker | 2 | 2 | 1 | 0 | 2 | 6 |
| Cricket worker | 1 | 2 | 2 | 1 | 3 | 6 |
| Outbox relay | 1 | 2 | 1 | 0 | 1 | 2 |
| Aviator engine | 1 | 2 | 2 | 0 | 2 | 4 |
| Aviator wallet repair | 2 | 2 | 2 | 0 | 4 | 4 |
| Four cron jobs (one run each) | 4 | 4 | 1 | 0 | 4 | 4 |
| Total | | | | | 28 | 50 |

These pool settings are configured in render.yaml. Instance counts in the proposed
column is a sizing recommendation. The Lottery worker now runs two lease-contending
instances; the other current instance counts remain unchanged. The
previous configuration had a total hard maximum of 30 connections.

Peak reconnect load can drive the three API pools from 9 pooled slots to 12 checked-out
slots and the eight gateway pools up to 16. The other services can simultaneously reach
22 connections, bringing the total to 50. Reconnects cannot open more connections through
the configured pools. They can queue, time out or be rejected, which is why the actual
storm drill is required. API and gateway checkout timeout is five seconds.

For one service rolling deployment, budget for its entire replacement fleet before the
old fleet drains. The largest overlap is the gateway, adding 16 connections. Add one
simultaneous migration connection and 12 reserved/operations connections (3 superuser and
9 operator/monitoring slots). The proposed peak is 50 + 16 + 1 + 12 = 79, leaving 21
connections against the assumed 100 limit. The current maximum with the same allowances
and the API's full overlap is 28 + 8 + 1 + 12 = 49.

Deploy one service at a time, keep cron runs from overlapping themselves, and count every
external consumer against the remaining 21 slots. A full simultaneous replacement fleet
would require 50 + 50 + 1 + 12 = 113 connections. Recalculate before raising instance
counts, adding processes per instance, changing pool limits or allowing concurrent deploys.
Measure pool checkout latency, saturation, PostgreSQL CPU/IO and active sessions during
both steady load and reconnects. Pool capacity alone establishes a connection ceiling.

## Generic socket capacity

Two gateway instances at 2,000 sockets each provide a theoretical aggregate cap of
4,000. Five instances provide 10,000 only with no spare capacity. Eight instances provide
16,000 slots, or 14,000 after losing one instance. With 10,000 connected clients, normal
utilization is 62.5% and N-1 utilization is 71.4%, assuming balanced distribution and one
generic socket per client. Browser tabs and reconnect overlap consume extra slots.

The API's fallback generic socket route and Aviator endpoint have separate service
constraints. The capacity plan assumes clients use VITE_WS_URL for the gateway. Redis
fan-out bandwidth, queue drops, instance memory/CPU, file descriptors, TLS handshakes,
distribution skew and DB ticket validation must be measured. The five-socket per-user
limit is process-local. A global distributed user cap is outside this step.

## Health and readiness

- /health is the Render liveness probe on API and gateway. It uses process-local state
  and performs no dependency requests.
- /ready and /readyz share DB connectivity, required schema tables, Alembic head,
  Redis ping, and required worker heartbeat checks. Dependency failure returns HTTP 503
  identifying the unavailable dependency or missing worker roles. DB and Redis checks
  have bounded waits.
- READINESS_REQUIRED_WORKERS is configured explicitly for the deployed API and gateway.
  A single-process development environment can deliberately configure a smaller list
  (including an empty JSON array if no external workers are required).
- Each worker refreshes an environment-scoped Redis key every 30 seconds with a 90-second
  TTL. The Aviator repair worker also publishes a heartbeat. At least one alive process per
  configured role is required. This is process liveness, so worker progress, leader leases,
  settlement lag and outbox lag remain distinct operational signals. A standby worker can
  be alive while doing no settlement work.

Keep Render healthCheckPath at /health. Monitor /ready separately and alert on dependency
failures. Readiness failures alone should not restart a process during a database outage.

## Load and recovery verification

The Phase 7 executable probes are staging-only and require explicit authorization flags
plus exact allowlisted HTTPS/WSS hostnames and synthetic account files. This work permits
localhost sat_test and Redis DB 15 only. The staging gate remains in place. See
[phase7-load-recovery.md](phase7-load-recovery.md) for the existing scenarios.

| Scenario | Required inputs and resources |
|---|---|
| 10,000 sustained read-only VUs | k6 executable, authorized staging frontend/API TLS endpoints, representative isolated topology, and load generator with tested capacity. Runner: tests/load/readonly_10k.js. |
| 10,000 persistent sockets | Python Phase 7 fanout runner, 10,000 distinct eligible synthetic accounts, authorized HTTPS API/WSS gateway, sufficient gateway instances, allowed browser Origin and active lottery publisher. |
| Reconnect storm | Same endpoints/accounts, synchronized close/reconnect runner, measured ticket issuance, handshake and recovery distributions, and account/auth capacity. |
| REST and Aviator actions | k6, authorized staging APIs, unique funded synthetic accounts, open Cricket fixture and team, valid active round and round-bound payloads. The current Aviator runner predates mandatory bet/cancel round_id and needs updating before its action results are meaningful. |
| Worker failover | Two controllable isolated workers per tested role with shared DB/Redis, verified leadership fencing, test rounds, and settlement/ledger snapshot evidence. The checked-in topology has one Aviator engine, lottery worker and Cricket worker, so takeover cannot be demonstrated there. |

The current Phase 7 Python socket probe also does not set Origin when opening a
connection. The gateway rejects absent or unapproved Origin, so supply the staging
frontend Origin in that probe before using its network results. No 10,000-user capacity
or recovery-time SLO can be established without these drills. Record raw samples,
p50/p95/p99, error rate, sustained accepted clients, DB pool saturation and the worker
epoch/ledger invariants for every run.

## Backup and restore

Run the local logical restore verification using an explicit local TEST_DATABASE_URL
for sat_test. The script rejects other hosts/databases and URL connection options;
it creates a randomly named sat_restore_test_* database, exports a repeatable-read
snapshot, makes a custom-format pg_dump, restores it with pg_restore, and compares
all public table row counts and deterministic row checksums, sequence values and
is_called flags, plus the Alembic revision.
Run with sat_test idle so uncommitted or concurrent sequence allocations cannot affect
the comparison.
The source is read-only during the dump. The scratch database is dropped by default;
pass --keep-restored-db to retain it for local inspection. The local test dump and
verification.json are stored in a dedicated system temporary directory. Restrict access
and delete them according to local test-data retention.

```powershell
# Set TEST_DATABASE_URL to the authorized localhost sat_test URL in this shell.
.\.venv\Scripts\python.exe -m scripts.verify_backup_restore --pg-bin 'C:\Program Files\PostgreSQL\18\bin'
```

For production recovery, an authorized operator must document the provider backup
retention, encryption/access controls, PITR capability, and PostgreSQL/Redis recovery
points. Restore a provider backup into a new isolated database with API, scheduled jobs,
workers and money-changing endpoints disabled. Compare database identity and Alembic
head, wallet balances and ledger history, settlement/outbox records and Aviator stream
anchors. Inspect discrepancies before promotion. Retain evidence, measure elapsed
request-to-ready restore time and the gap between last acknowledged and last recovered
write. Verify Redis stream persistence and recovery separately, since PostgreSQL backup
alone cannot recreate a Redis stream. Never overwrite the active database during a drill.

The local logical copy test measures dump, restore and checksum verification time.
Provider PITR, encrypted backup retention, maximum production restore time, and actual
production RPO/RTO still require an isolated provider drill.

### Local drill evidence

The latest run completed successfully, with output from the actual PostgreSQL command-line
utilities and a checksum comparison of source and restored database.

| Measurement | Value |
|---|---:|
| Backup bytes | 211,792 |
| Dump and source manifest | 0.602 s |
| Restore including scratch database creation | 1.287 s |
| Restore and verify | 1.550 s |
| Public tables checked | 63 |
| Rows checked | 62 |
| Sequences checked | 38 |
| Wallet rows | 4 |
| Wallet ledger rows | 9 |
| Table or sequence mismatches | 0 |

The restored migration revision matched the source, c31e7b2a48d9. The repository head is
d943b2a801fc. The test database stamp is one revision behind, so readiness correctly
rejects the old revision until migrations are applied. The isolated restore database
was removed after verification.

The final local readiness probe returned HEALTHY for /health, PING=True on Redis
DB 15, and HTTP 503 with dependency=postgres for both API and gateway readiness
because the sat_test Alembic stamp differs from the repository head. No restore
scratch databases remained.

Verification runs used pytest --timeout=30 -rs. The readiness/gateway/load-safety/
metrics/production-config regression run passed 44 tests. The real Redis, budget,
backup safety and worker failover run passed 11 and failed 3. The final readiness
and budget/backup safety rerun passed 19 tests. No tests were skipped.

## Readiness verdict

**Not ready for 10,000 concurrent production users.**

- Production database limit, sustained load, reconnect capacity and network percentiles
  remain unverified. The local Phase 7 fanout and reconnect invocations exited 1 at
  the staging guard before sending traffic. k6 is unavailable.
- The local real-engine takeover regression suite still fails in BETTING and RUNNING
  for Redis-only rounds. The missing-row-at-takeoff test also fails (7 instead of 8).
- Prior full-suite evidence includes the lottery scheduler/read-endpoint/relay failures.
  The checked-in lottery scheduler owner is vercel, outbox and epoch enforcement are off,
  and production failover replicas are insufficient. These feature/configuration decisions
  require a separate reviewed step.
- The local migration stamp is behind the repository head.
- Logical PostgreSQL restore was verified on a small test database. Managed provider
  backup/PITR and Redis recovery have yet to be demonstrated.
