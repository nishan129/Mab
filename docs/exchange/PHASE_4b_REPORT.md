# Phase 4b report

## Changes

- `CricketService._settle_market` now locks pending cricket bets in user/id order,
  then locks all involved wallets in ascending `user_id` order. Bet calculations
  and updates are unchanged.
- `CricketService.get_match_by_id` builds its response and rolls back the read
  session instead of committing derived odds changes.

## Verification

Configured PostgreSQL connection check failed:

```text
PostgreSQL unavailable: OperationalError (psycopg.OperationalError) connection failed: connection to server at "127.0.0.1", port 5432 failed: Permission denied (0x0000271D/10013)
Is the server running on that host and accepting TCP/IP connections?
```

Full regression command: `.venv\\Scripts\\python.exe -m pytest -x --timeout=60 -q`

```text
tests\\test_admin.py ... Timeout
File "...\\tests\\test_admin.py", line 7, in test_admin_backoffice_operations
    client.post("/api/account/register", ...)
File "...\\starlette\\testclient.py", in _portal_factory
    with anyio.from_thread.start_blocking_portal(**self.async_backend) as portal:
File "...\\anyio\\from_thread.py", in start_blocking_portal
    portal = future.result()
File "...\\concurrent\\futures\\_base.py", in result
    self._condition.wait(timeout)
```

The run timed out while starting the Starlette/AnyIO TestClient portal; no test
pass/fail count was produced. PostgreSQL-dependent integration tests could not
run in this environment.

## Not completed

This phase remains partial. Automatic exchange market suspension on live/stale
provider state, unmatched-reserve release at match start, cancel configuration,
admin suspend/reopen/exposure/void/reconciliation endpoints, and regression tests
for the two fixes were not implemented. No claim is made that Phase 4b is complete.
