# Phase 1B deployment foundation

## Render services

`render.yaml` defines the API web service, lottery worker, and cricket worker only. It does not define an Aviator engine worker or a WebSocket gateway. Render's managed edge terminates TLS and routes the API service. `/health` remains the API liveness endpoint; `/readyz` checks PostgreSQL connectivity, required tables and Alembic head, and Redis ping. The Blueprint health check deliberately remains `/health` so a dependency outage does not turn liveness into a restart loop. Worker health is process liveness as observed by Render; workers do not expose an HTTP health endpoint.

The Blueprint refers to externally provisioned PostgreSQL and Redis through unsynchronized environment variables. Supply the same resource URLs to all three services. Set real production values in the Render dashboard; the Blueprint contains no credential values. The `BACKEND_CORS_ORIGINS` entry is also dashboard-supplied because the production frontend hostname is not established in this repository. Sentry is optional and initializes only when its DSN is supplied.

The Blueprint pins Singapore as the initial region. Verify PostgreSQL and Redis are in a compatible nearby region before creating services: Render does not allow changing a service's region after creation. These services use paid plans because Render's pre-deploy command (migration release step) is available on supported paid instances.

## PostgreSQL connection budget

Configured SQLAlchemy limits are pool size 2 plus maximum overflow 1 per process. The API is configured for two instances; each worker is one instance.

| Service | Instances | Per-instance limit | Maximum |
| --- | ---: | ---: | ---: |
| API | 2 | 2 + 1 | 6 |
| Lottery worker | 1 | 2 + 1 | 3 |
| Cricket worker | 1 | 2 + 1 | 3 |
| Outbox relay (Phase 2A) | 1 | 2 + 1 | 3 |
| **Application total** | **5** |  | **15** |

Lottery/cricket advisory-lock connections are drawn from their pools, so each is included in the worker's three-connection limit. A migration process may briefly open one extra connection, making the planned peak 16 during release. Reserve at least four more connections for administration, monitoring, and operational headroom: target a PostgreSQL connection limit of at least 20 for this deployment, and verify the actual provider limit and any pooler limit before rollout. The calculation excludes any other services sharing the database; include them before production deployment.

## Migration release step

For an API deploy, Render runs `alembic upgrade head` as `preDeployCommand` before starting the new web version. This serializes migrations with the API release rather than running them at each API process startup. Do not run the command manually against production as part of this phase. No migration was authored or executed in Phase 1B. Before a future schema change, use an expand/contract migration compatible with both the currently deployed and candidate application versions, back up the database, confirm a rollback path, then deploy. If the migration fails, Render must not promote the new API; inspect the release log and database before retrying. Schema rollback is a separate reviewed migration, not an automatic downgrade.

## Deploy and rollback runbook

1. Confirm the target is staging, the service region matches PostgreSQL/Redis, and the database has room for the 17-connection budget plus other consumers.
2. Review Blueprint changes and populate required dashboard environment variables for each service. Use real secrets only in Render's secret fields; set production CORS origins explicitly.
3. Apply the Blueprint and deploy the API. Review the pre-deploy migration log, then verify `/health` returns healthy and `/readyz` returns ready.
4. Deploy lottery and cricket workers. Confirm each process remains up, acquires leadership as expected, and emits its existing tick/sync logs and Redis metrics.
5. Run staging smoke checks and the documented baseline procedure; monitor API logs, worker logs, DB connections, Redis, and Sentry.

Rollback: stop or roll back the affected Render service to its prior image/configuration; for a bad worker release, stop that worker while the previous service/version is restored. For an API rollback, use Render's prior deploy only when the new schema remains backward-compatible. If the release migration changed schema incompatibly, restore from the verified backup or perform a reviewed forward repair; do not assume reverting the container reverses database changes. Keep the previous deployment available until health, readiness, and worker behavior are confirmed.

## Unverified deployment inputs

No Render account, staging service, database, Redis instance, production domains, or provider connection limit was available to inspect from this workspace. The Blueprint structure and image were not deployed. Confirm Render's current plan availability and selected-region support before applying it.
