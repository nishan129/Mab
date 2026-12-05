# Phase 3a report: pure matching planner

## Delivered

- `docs/exchange/MATCHING_RULES.md` documents crossing, maker-price execution,
  price-time priority, partial fills, time-in-force, self-match handling, and
  cricket examples for both taker sides.
- `app/services/exchange_matching.py` plans book fills and returns the fills,
  mutated copies of resting order states, and the taker's updated order state.
  It performs no database or wallet writes.
- `plan_house_fallback` is separate, defaults to disabled by
  `EXCHANGE_HOUSE_LIQUIDITY_ENABLED`, and caps available matched stake by the
  remaining market, selection, and user exposure allowances. The caller must
  invoke it only after book matching leaves a remainder.
- `tests/test_exchange_matching.py` covers taker direction, partial fills,
  price-time priority, price improvement, FOK/IOC, self-match skip, house caps,
  and no overfill.

## Verification

Command: `.venv\\Scripts\\python.exe -m pytest tests/test_exchange_matching.py -v`

```text
============================= test session starts =============================
platform win32 -- Python 3.12.13, pytest-9.2.0, pluggy-1.7.0
rootdir: C:\\Users\\Nishant Borkar\\OneDrive\\Desktop\\rea\\SAT
configfile: pyproject.toml
plugins: anyio-4.16.0, asyncio-1.5.0, timeout-2.4.0
collecting ... collected 7 items

tests/test_exchange_matching.py::test_taker_back_matches_resting_lay_at_maker_price PASSED
tests/test_exchange_matching.py::test_taker_lay_matches_resting_back_at_maker_price_and_refunds PASSED
tests/test_exchange_matching.py::test_partial_fill_multiple_resting_orders_and_price_time_priority PASSED
tests/test_exchange_matching.py::test_self_match_is_skipped_without_cancelling_resting_order PASSED
tests/test_exchange_matching.py::test_fok_is_all_or_nothing_and_ioc_cancels_remainder PASSED
tests/test_exchange_matching.py::test_house_disabled_by_default_and_enabled_fill_respects_each_cap PASSED
tests/test_exchange_matching.py::test_no_overfill_across_many_orders PASSED

=============================== warnings summary ===============================
tests/conftest.py:4
  StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
    from starlette.testclient import TestClient

======================== 7 passed, 1 warning in 0.71s =========================
```

This phase is pure matching logic only. It does not persist orders, calculate
wallet reservations, call an API, publish events, or settle matches.
