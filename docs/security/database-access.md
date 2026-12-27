# PostgreSQL runtime and migration access

## Identities and privileges

Use two PostgreSQL login roles in the dedicated SAT database:

- `sat_migrator` is used only by Alembic. It owns the SAT schema objects and has `USAGE, CREATE` on `public`.
- `sat_runtime` is used by the API, WebSocket gateway, workers, and database-backed cron processes. It has no ownership, database or schema `CREATE`, `SUPERUSER`, `CREATEROLE`, `CREATEDB`, replication, or `BYPASSRLS` capability.

Run [bootstrap_sat_roles.sql](../../scripts/sql/bootstrap_sat_roles.sql) as the database operator. It is repeatable and contains no password. Provision each role's password through the database provider's secret UI or an interactive password command. Do not grant `sat_runtime` membership in `sat_migrator` or another privileged role.

Run Alembic with `MIGRATION_DATABASE_URL` only. It refuses to use `DATABASE_URL` as a fallback. In production set `MIGRATION_MODE=true`; the migration process then requires a TLS-verified migration DSN and rejects a runtime `DATABASE_URL`. Runtime processes require `DATABASE_URL` and reject `MIGRATION_DATABASE_URL`. Both production DSNs require `sslmode=require`, `verify-ca`, or `verify-full`, plus `gssencmode=disable`.

After each migration, run [grant_sat_runtime.sql](../../scripts/sql/grant_sat_runtime.sql) as `sat_migrator`. The grant script first revokes current grants and reapplies the explicit runtime table/column allowlist. Default privileges revoke future table, sequence, and function access from `PUBLIC` and `sat_runtime`; new objects remain private until their runtime use is reviewed and added to the allowlist. The script checks role attributes, database/schema `CREATE`, and ownership.

On an existing database, first inventory owners and grants on a restored copy. Do not change owners in place until the provider's database owner, extensions, and current object ownership have been reviewed. Migrations must run as `sat_migrator` so new tables and sequences receive the expected owner and default ACLs.

## Release ordering

Render service auto-deploy is disabled for all API, gateway, worker, and cron services in `render.yaml`; the API's pre-deploy migration command is removed. The separate GitHub Actions workflow `.github/workflows/render-migrate.yml` is a manual migration job. It receives only `MIGRATION_DATABASE_URL`, checks out the selected release ref, and runs `alembic upgrade head`.

Configure the GitHub environment `sat-production-migrations` with required reviewer approval and add `MIGRATION_DATABASE_URL` as an environment secret. Do not add that value to any Render service or shared Render environment group. After the workflow succeeds, deploy the **same commit** manually to each Render API, gateway, worker, and cron service. Do not deploy application services while the migration workflow is pending or failed. Runtime services also check `alembic_version` against the code's Alembic head before serving traffic or starting database-backed worker/cron work, so a service deployed early fails closed instead of operating against an older schema.

Migrations still need the expand/migrate/contract pattern so the old release can operate while an additive migration is applied. Keep the previous release active until the migration job succeeds. For this Phase 2 change, rollback means redeploying the previous application commit against the unchanged schema; do not run an Alembic downgrade as an automatic rollback. If a future migration is not backward-compatible, pause traffic/workers and use its reviewed recovery plan instead of rolling application code back.

## Local verification

Use disposable local PostgreSQL databases and roles. Run the bootstrap script twice, run `alembic upgrade head` as `sat_migrator`, then apply the grants as `sat_migrator`. Connect as `sat_runtime` and verify the wallet, betting, settlement, and admin application flows. Confirm a runtime `CREATE TABLE` fails, `sat_runtime` owns no database/schema objects, and its PostgreSQL role attributes are all restricted. Keep the runtime table allowlist current with each schema change.

The SQL follows PostgreSQL's [role attribute](https://www.postgresql.org/docs/current/role-attributes.html), [default privilege](https://www.postgresql.org/docs/current/sql-alterdefaultprivileges.html), and [grant](https://www.postgresql.org/docs/current/sql-grant.html) rules.
