# Phase 5B scheduler ownership

## Inventory

| Active or configured loop | Cadence | Work performed | Owner/status |
|---|---:|---|---|
| Vercel Cron (`frontend/vercel.json`) | `* * * * *` (every minute) | `GET /api/v1/lottery/cron/tick` through the `/api/*` rewrite; Bearer `CRON_SECRET` must match backend `LOTTERY_CRON_SECRET` | Current/default owner is `vercel`; entry is retained |
| Lottery Render Cron (new) | `* * * * *` (every minute) | `python -m app.workers.lottery_tick_cron` calls the same protected endpoint with `X-Scheduler-Owner: render` | Configured but gated off by `LOTTERY_RENDER_CRON_ENABLED=false` until staging switch |
| Lottery worker | `LOTTERY_WORKER_INTERVAL_SECONDS` (Render: 1 second) | `LotteryService.tick`, period creation/sealing/settlement and event fanout | Runs only when shared `LOTTERY_TICK_OWNER=worker`; otherwise standby |
| API lottery lifespan clock | 1 second | Calls `LotteryService.tick` in-process | Development-only; requires `ENABLE_BACKGROUND_CLOCK=true` and owner `worker`. Production rejects the background-clock flag |
| API cricket lifespan clock | At least `CRICKET_SYNC_INTERVAL_SECONDS` (Render worker setting: 1,800 seconds) | Provider sync and settlement | Development-only lifespan task; production rejects background clock |
| Cricket worker | At least `CRICKET_WORKER_INTERVAL_SECONDS` (Render: 1,800 seconds), then provider-returned cooldown | Provider fetch, match update and settlement | Continuous managed worker; not migrated to Cron |
| Outbox relay | 0.25 second idle poll; backlog metrics every 10 seconds | Publishes pending outbox rows to Redis Pub/Sub | Continuous managed worker; not a Cron job |
| Aviator engine | State machine: 5 second betting phase, 3 second crash pause; lease renew every 2 seconds | Redis-leased round transitions | Continuous managed worker; not a Cron job |
| Wallet reconciliation (new) | Daily, 02:00 UTC | `python -m app.workers.maintenance wallet-reconciliation --limit 1000 --timeout-seconds 300` | Render Cron only; read-only; owner flag must be `render` |
| Market report (new) | Daily, 02:30 UTC | `python -m app.workers.maintenance market-report --window-hours 24 --timeout-seconds 300` | Render Cron only; read-only; owner flag must be `render` |
| Live wins SSE | Per connected client, polls database every 2 seconds | Streams recent wins | Request-scoped SSE polling, not a scheduled background job |
| Cricket exchange Redis fanout | Event-driven, reconnect backoff from 1 to 30 seconds | Relays Pub/Sub events and requests resync on reconnect | Subscriber lifecycle, not a scheduled job |

The legacy `live_score_poller` function in `cricket_live_stream.py` has a configurable 3-second tick but is not started by the current API lifespan; it is not an active scheduler. Render's five-field UTC cron syntax supports the approved every-minute expression `* * * * *`; Render's official cron patterns explicitly list it. Render serializes runs per Cron service: if one run is still active at the next scheduled time, the next run is delayed until it finishes. Render does not promise missed-run catch-up, and stops a run at 12 hours. The lottery command's HTTP request times out after 25 seconds. The two read-only maintenance commands enforce a 300-second wall-clock limit and PostgreSQL statement timeout. [Render Cron docs](https://render.com/docs/cronjobs), [Render cron patterns](https://github.com/render-oss/skills/blob/main/skills/render-cron-jobs/references/cron-patterns.md).

Render's docs show no limit blocking a once-per-minute Cron expression. Render also documents support for any number of Cron services on any plan tier; each Cron service has a $1/month minimum charge. The selected `0.5c-512mb` plan is shared by all three new service entries. [Render plan comparison](https://render.com/docs/render-vs-vercel-comparison).

## Ownership and no-overlap guarantee

The API and lottery worker both read `LOTTERY_TICK_OWNER` from the shared Render environment group `sat-lottery-scheduler-owner`. Valid values are `off`, `vercel`, `render`, and `worker`; the default/deployed value remains `vercel` while the Vercel Cron entry exists. The API endpoint authenticates first, then ignores a request whose `X-Scheduler-Owner` does not match the configured owner. A missing owner header is treated as `vercel`, matching the existing Vercel request. The worker runs its loop only for owner `worker`.

The Render Cron caller has its own gate `LOTTERY_RENDER_CRON_ENABLED=false` in its service group. It sends `X-Scheduler-Owner: render`; mismatch is a logged successful no-op, so enabling its service before the ownership switch cannot tick. The underlying PostgreSQL advisory lock plus durable epoch and period row locks remain defense in depth against manual calls, stale processes, or accidental duplicate invocations.

### Staging and production switch order

1. Leave the Vercel schedule present. Keep API/worker shared owner `vercel` and Render Cron gate false. Set `LOTTERY_CRON_SECRET` on Render to match Vercel's `CRON_SECRET`; set `LOTTERY_TICK_API_URL` to the backend origin. Deploy the gated Render Cron service.
2. In staging, set `LOTTERY_RENDER_CRON_ENABLED=true` and deploy the Cron service while the API owner is still `vercel`. Confirm the Render run logs `owner_mismatch` and exits cleanly; Vercel remains the only active owner.
3. Change the shared `sat-lottery-scheduler-owner` group to `render`, then redeploy both API and lottery worker. Render calls now tick; the Vercel entry remains installed but its calls are ignored. Confirm each minute's Render run logs `status=ok` (or `leader_active` only during an intentional manual/worker transition), the API/worker use the same owner group, and settled issue IDs are unique.
4. Observe staging runs and settlement metrics through at least one complete period boundary and verify that a manually skipped/missed run is recovered by the next successful run. Do not remove the Vercel entry in this phase.
5. For production, first enable and deploy the Render Cron service while production owner remains `vercel` (the result is a safe no-op). Then switch the shared owner group to `render` and redeploy API and worker. Retain the Vercel entry until you confirm staging was clean and separately authorize its removal.

To use the protected endpoint manually, send `X-Cron-Secret` and `X-Scheduler-Owner` matching the currently selected owner. During normal worker ownership, the endpoint returns `leader_active` when the worker holds the advisory lock. It remains available as an operator fallback and still rejects unauthorized calls.

## Missed runs and alerts

`LotteryService.tick` scans every period in `OPEN` or `SEALED` state whose end time has passed, ordered by end time. It does not derive the next period from the prior tick, so a later successful run can settle elapsed periods without skipping them. A duplicate settlement sees `SETTLED` under the period row lock and returns no result; the existing ledger payout idempotency key prevents a duplicate wallet credit.

Render Cron exits nonzero on request/HTTP/JSON failures and logs the exception; the lottery caller also reports the exception to Sentry when configured. Subscribe the Render workspace/service to failed-run email or Slack notifications in the dashboard; Render records a run as failed when its process exits nonzero. Render does not automatically retry failed runs, so the next scheduled invocation performs the catch-up scan. [Render Cron docs](https://render.com/docs/cronjobs), [Render cron error handling](https://github.com/render-oss/skills/blob/main/skills/render-cron-jobs/references/cron-patterns.md).

## Rollback

1. Set the shared owner group back to `vercel` and redeploy API and lottery worker. This gates Render off and resumes Vercel on its next minute.
2. Set `LOTTERY_RENDER_CRON_ENABLED=false` and redeploy the Render Cron service.
3. Keep the Vercel cron entry and protected endpoint. If Vercel cannot run, set the shared owner to `worker` to resume the continuous worker loop, or use the authenticated endpoint manually with the matching owner header.
4. Leave read-only reports scheduled or set each report owner to `off` and redeploy those Cron services. No schema rollback is needed.

## Verification limits

The local tests can prove ownership gating, duplicate settlement, and missed-period scan behavior. Render service creation, staging schedule timing, Render dashboard failure notifications, the production/Vercel secret match, and actual once-per-minute delivery require access to the Render and Vercel projects and must be confirmed in staging before production ownership changes.
