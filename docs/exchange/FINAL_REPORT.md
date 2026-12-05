# Cricket exchange implementation report

## Scope and status

This report records the exchange work present in the workspace after the
requested phases. Phase 6 did not add features. Its focused regression run
found one compatibility bug in `get_match_by_id`; the fix is recorded below.

### Implemented and locally verified

- Decimal exchange math and pure matching planner, including price-time
  priority, partial fills, TIF behavior, maker pricing, self-match skip, and
  house fallback cap checks.
- Exchange SQLAlchemy models/settings and wallet-ledger additive migration
  source files.
- In-process SSE primitives with after-commit/rollback event hooks, filtered
  user events, book snapshots, and replay IDs.
- Frontend display of exchange book/order fields and submission UX.
- Legacy match GET continues to persist generated status/prices, now with a row
  lock. Cricket settlement wallet locks are ordered by user ID.

### Partial or missing

- The exchange order API and full transactional order service are not complete.
  Open orders, submit, cancel, exposure, wallet transaction, and fill endpoints
  are not available end-to-end. The frontend order controls therefore could
  not be integration tested.
- Exchange suspension/admin workflows and complete settlement/void behavior are
  incomplete. No settlement, house, commission, or order concurrency guarantee
  is established by the tests run here.
- No exchange concurrency or randomized lifecycle invariant tests are present.
- The backend exchange book aggregates prices without selection labels.
- SSE uses process-local fan-out. Redis pub/sub is not implemented; multi-worker
  clients may miss events until snapshot/reconnect.

## Phase 6 verification

### PostgreSQL concurrency

PostgreSQL was unavailable. The configured `localhost:5432` connection returned:

```text
OperationalError (psycopg.OperationalError) connection failed: connection to server at "127.0.0.1", port 5432 failed: Permission denied (0x0000271D/10013)
Is the server running on that host and accepting TCP/IP connections?
```

No real-PostgreSQL concurrency tests ran. In particular, the 50-order, duplicate
idempotency, overfill, cancel-vs-match, settlement-vs-placement, deadlock, and
conservation scenarios remain unverified.

### Focused exchange and cricket regression tests

Command:
`.venv\\Scripts\\python.exe -m pytest tests/test_exchange_math.py tests/test_exchange_matching.py tests/test_exchange_stream.py tests/test_cricket_exchange.py tests/test_cricket_market_bettability.py tests/test_cricket_provider_response.py --timeout=60 -q`

Initial run exposed two failures:

```text
2 failed, 55 passed, 1 warning in 2.91s
test_upcoming_model_market_is_open_and_confirmation_accepts_displayed_price[BACK]
test_upcoming_model_market_is_open_and_confirmation_accepts_displayed_price[LAY]
Expected persisted match_status OPEN; found SUSPENDED.
```

Fix: `get_match_by_id` now selects the match `FOR UPDATE` before applying and
committing the derived status, preserving legacy behavior while protecting the
write. Final focused run:

```text
.........................................................                [100%]
57 passed, 1 warning in 1.43s
```

The warning is Starlette's TestClient/httpx deprecation warning.

### Full suite

Command: `.venv\\Scripts\\python.exe -m pytest --timeout=60 -q`

The suite collected 134 tests (`pytest --collect-only -q`), but did not produce
a final summary. It timed out in `tests/test_admin.py` while TestClient started
the AnyIO blocking portal. The stack ends waiting for `future.result()` in
`anyio.from_thread.start_blocking_portal`; no test pass/fail/skip totals can be
reported for the full run. The focused 57-test run above completed.

## Fixes in Phase 6

- Fixed `get_match_by_id` to lock its row before persisting generated odds/status.
  This resolved the two failing legacy market-bettability tests.
- No other bug fixes were made during Phase 6.

## Files added or changed

Files added across the exchange work include:

- `app/models/exchange.py`
- `app/services/exchange_math.py`
- `app/services/exchange_matching.py`
- `app/services/exchange_order_service.py` (partial)
- `app/services/exchange_settlement_service.py` (partial)
- `tests/test_exchange_math.py`
- `tests/test_exchange_matching.py`
- `tests/test_exchange_stream.py`
- `docs/exchange/MATCHING_RULES.md`
- `docs/exchange/PHASE_3a_REPORT.md`
- `docs/exchange/PHASE_4b_REPORT.md`
- `docs/exchange/PHASE_5a_REPORT.md`
- `docs/exchange/PHASE_5b_REPORT.md`

Files changed include `app/config.py`, `app/main.py`, `app/models/__init__.py`,
`app/models/wallet.py`, `app/services/cricket_live_mixin.py`,
`app/services/cricket_live_stream.py`, `app/services/cricket_service.py`,
`frontend/src/components/cricket/CricketBettingModal.tsx`, and
`frontend/src/services/cricketService.ts`.

Migration files present: `b181109fec7f_sync_database_schema.py` and
`c34e7a219b60_add_exchange_wallet_ledger_fields.py` (head revision
`c34e7a219b60`). The migration chain was not executed because PostgreSQL was
unavailable. To apply: `alembic upgrade head`. To roll back the latest revision:
`alembic downgrade -1`; this removes the two additive `wallet_ledger` columns
and their indexes. This does not remove earlier exchange tables from
`b181109fec7f`.

## API surface and examples

Only the following exchange HTTP routes were verified in the app OpenAPI schema:

```http
GET /api/cricket/exchange/markets/{match_id}/book
```

Example response (current raw response shape):

```json
{"matchId":"cric_api_example","marketType":"MATCH_WINNER","version":3,"status":"OPEN","back":[{"price":"1.900","availableSize":"250.00"}],"lay":[{"price":"1.950","availableSize":"100.00"}]}
```

```http
GET /api/cricket/exchange/stream?match_id=cric_api_example
Last-Event-ID: 17
```

The stream requires existing user authentication and carries SSE `book`,
`order`, `wallet`, `market`, and `snapshot` events. Private event payloads are
filtered by user ID. Order creation/listing/cancellation, matches, exposure,
and wallet transaction endpoints requested in Phase 3b are not implemented;
therefore no truthful request/response examples for them can be supplied.

## Risks and limitations

- Single-worker SSE fan-out; no Redis pub/sub.
- No in-play pricing; current live cricket markets are suspended by legacy
  bettability rules.
- Provider sync and result publication can be delayed by polling intervals,
  provider quota, or provider outages.
- PostgreSQL migrations and concurrency behavior have not been exercised.
- The full Python suite currently stalls at the TestClient portal in this
  environment, preventing a complete regression count.
- Frontend build passes, but order APIs are missing, so exchange order UX is not
  end-to-end functional yet.

## Production readiness

Not production ready. The completed pure math/matching/SSE tests pass, but the
full suite has no final result, PostgreSQL concurrency and migrations were not
tested, and core order, admin suspension, and settlement paths remain partial.
