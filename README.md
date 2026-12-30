
# SAT Gaming Backend 

## Lottery settlement on serverless deployments.

Expired lottery periods settle lazily when the current period, history, or bet endpoint is
called. The database row lock and settled status keep retries from paying a period twice.
The frontend continues to poll these REST endpoints every four seconds, so result updates do
not depend on WebSockets.

The Vercel production schedule remains in `frontend/vercel.json` until Render Cron has
completed a clean staging run and its removal is separately approved. Render Cron is configured
for the same every-minute schedule, but starts disabled. `LOTTERY_TICK_OWNER` in the shared
Render scheduler owner group selects exactly one caller (`vercel`, `render`, `worker`, or `off`);
the worker stands by unless owner is `worker`, and the protected endpoint ignores callers whose
`X-Scheduler-Owner` does not match. Vercel requests without that header are treated as `vercel`.
Set Vercel's `CRON_SECRET` and backend `LOTTERY_CRON_SECRET` to the same random value. Render's
caller uses `LOTTERY_CRON_SECRET` and `LOTTERY_TICK_API_URL`. See
[`docs/phase5b-scheduler-ownership.md`](docs/phase5b-scheduler-ownership.md) for the staging
switch and rollback steps. Render accepts `* * * * *` and serializes overlapping runs; a missed
tick is recovered by the next tick's scan of every expired period.

`ENABLE_BACKGROUND_CLOCK` defaults to `false`. Set it to `true` only when running the backend
on a long-lived host that should run the lifespan lottery clock. Serverless
deployments should leave it off and use the scheduled endpoint. No database migration is
needed for this phase.

## Cricket fixtures in local development

Start the backend from the repository root using the backend virtual environment:

```sh
python run.py
```

In development and staging, the API starts the Cricket worker automatically when
`CRICKETDATA_API_KEY` is set in the root `.env`. Apply the latest Alembic migration
before starting the backend. The worker shares `CRICKET_DAILY_HIT_LIMIT` (100 by
default) between the scoreboard and detailed match requests. The Arena's Live,
Today and Tomorrow tabs read the saved scoreboard and detailed fixtures from
PostgreSQL. Production runs the dedicated `python -m app.workers.cricket_worker` service.
