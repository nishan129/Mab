# SAT Gaming Backend

## Lottery settlement on serverless deployments

Expired lottery periods settle lazily when the current period, history, or bet endpoint is
called. The database row lock and settled status keep retries from paying a period twice.
The frontend continues to poll these REST endpoints every four seconds, so result updates do
not depend on WebSockets.

The Vercel production schedule in `frontend/vercel.json` calls
`GET /api/v1/lottery/cron/tick` once per minute. That path is forwarded to the backend by the
existing `/api/*` rewrite. Set Vercel's `CRON_SECRET` and the backend's `LOTTERY_CRON_SECRET`
to the same long random value. The endpoint accepts Vercel's `Authorization: Bearer ...`
header and an `X-Cron-Secret` header for external schedulers. It returns only event counts,
not seeds or wallet details.

`ENABLE_BACKGROUND_CLOCK` defaults to `false`. Set it to `true` only when running the backend
on a long-lived host that should run the lifespan lottery and cricket clocks. Serverless
deployments should leave it off and use the scheduled endpoint. No database migration is
needed for this phase.
