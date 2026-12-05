# Phase 5a report: real-time backend

## Implemented

- Added a separate exchange SSE endpoint at `/api/cricket/exchange/stream`.
  It authenticates using the existing `get_current_user` dependency.
- Added a public snapshot endpoint at `/api/cricket/exchange/markets/{match_id}/book`.
  It returns only aggregated BACK/LAY price levels and available size, plus the
  market status and book version. User identifiers are not included.
- Exchange order and settlement code queues book, order, wallet, and market
  events on the SQLAlchemy session. The `after_commit` hook publishes queued
  events; `after_rollback` clears them. User-scoped events are filtered against
  the authenticated user ID.
- Events have monotonically increasing process-local IDs. Reconnect uses
  `Last-Event-ID` or `last_event_id`; replay gaps trigger a book snapshot.
- The original live-score broadcaster and its keepalive/slow-client queue remain
  unchanged.

## Worker limitation

`runtime_cache.py` exposes TTL cache operations only; it does not expose Redis
pub/sub. Exchange SSE fan-out therefore remains process-local. Multi-worker
deployments can miss exchange events published by another worker until a client
reconnects and requests a snapshot. A shared Redis pub/sub adapter is not included.

## Verification

Command: `.venv\\Scripts\\python.exe -m pytest tests/test_exchange_stream.py -v`

```text
============================= test session starts =============================
platform win32 -- Python 3.12.13, pytest-9.2.0
rootdir: C:\\Users\\Nishant Borkar\\OneDrive\\Desktop\\rea\\SAT
configfile: pyproject.toml
plugins: anyio-4.16.0, asyncio-1.5.0, timeout-2.4.0
collecting ... collected 4 items

tests/test_exchange_stream.py::test_events_are_queued_for_after_commit_and_discarded_on_rollback PASSED
tests/test_exchange_stream.py::test_user_specific_events_are_not_visible_to_other_users PASSED
tests/test_exchange_stream.py::test_reconnect_replays_after_event_id_or_requests_snapshot_on_gap PASSED
tests/test_exchange_stream.py::test_book_event_version_is_carried_for_gap_detection PASSED

=============================== warnings summary ===============================
tests/conftest.py:4
  StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.

======================== 4 passed, 1 warning in 0.66s =========================
```

No real PostgreSQL or multi-process Redis integration test was run. The current
order service and settlement paths are still incomplete from earlier phases;
this report verifies the event queue/filter/replay primitives, not end-to-end
exchange trading publication under database transactions.
