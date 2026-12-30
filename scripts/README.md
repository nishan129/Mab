# Aviator local reproduction

To inspect stuck, already-debited main-wallet bets without changing data, set
TEST_DATABASE_URL and DATABASE_URL to the same local test database, then run
scripts/aviator_stuck_bets.py with --dry-run. The query refuses non-local
databases and runs inside a read-only transaction.

Run only with disposable local services. Set `TEST_DATABASE_URL` and `DATABASE_URL`
to the same localhost PostgreSQL URL whose database name contains `test`,
`REDIS_URL=redis://localhost:6379/15`, a harmless local `SECRET_KEY`,
`AVIATOR_REPRO_BASE=http://127.0.0.1:8000`, and `AVIATOR_REPRO_PASSWORD`
to a disposable local test password. The script rejects non-local database,
Redis DB 15, and API hosts and redacts passwords, tokens, and WebSocket tickets from
its output. To target the running local app on Redis DB 0, pass
`--app-redis-db` explicitly; this only changes the selected DB and never flushes it:

```powershell
.\.venv\Scripts\python.exe scripts/aviator_phase2_repro.py --app-redis-db
```

From the repository root, run:

```powershell
.\.venv\Scripts\python.exe scripts/aviator_phase2_repro.py
```

For the Redis-stopped fallback scenario, stop only the local Redis service,
set `$env:AVIATOR_REDIS_STOPPED='1'`, run the same command, and restart Redis.
## Administrator authenticator enrollment

After applying the Phase 2 migration, run `python scripts/enroll_admin_totp.py` from a trusted interactive shell. Supply the existing operator's user ID, a unique Base32 seed from a trusted authenticator setup, and its current code. The prompts hide the seed and code. Initial enrollment can bootstrap the first Super Admin. Later role changes use the admin console. Operators sign in again after promotion and use a fresh authenticator code for each protected action.
