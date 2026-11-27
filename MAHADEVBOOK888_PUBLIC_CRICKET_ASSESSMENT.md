# MahadevBook888 public cricket backend assessment

**Target:** https://mahadevbook888.com/game-detail/36361505  
**Reviewed:** 2026-11-27 (Asia/Kolkata)  
**Scope:** Public logged-out page and a clean-profile Chromium network capture. No login, account creation, bet placement, security-control bypass, or wager was performed.

## Summary

The target's cricket page calls a service layer on **`api.1xbetfair.me`** and **`odds.1xbetfair.me`**. This is verified by captured browser requests, not inferred from the displayed market UI. The capture found:

- `GET /api/guest/menu` on `api.1xbetfair.me`.
- `POST /api/guest/event/36361505` on `api.1xbetfair.me`; its JSON response supplies event, match-odds, bookmaker, fancy, and market structures.
- Repeated `POST /ws/getMarketDataNew` on `odds.1xbetfair.me`; the page sends twelve repeated `market_ids[]` form fields and receives JSON containing an array of twelve pipe-delimited strings.
- Repeated `POST /ws/getScoreData` on `odds.1xbetfair.me` with form field `event_id=36361505`; it returns an HTML score widget.

Across an approximately eight-second logged-out capture, `getMarketDataNew` was requested 15 times at roughly 0.59–0.61 second intervals after the first call. `getScoreData` was requested 8 times at approximately one-second intervals. This supports **HTTP XHR polling** as the observed update mechanism for this page state. No WebSocket transaction was recorded during this finite capture. A Socket.IO client script is also referenced by the page, but that does not establish a live Socket.IO connection.

The publicly visible service host is `1xbetfair.me`; the upstream cricket scorer/odds origin behind it is **not identified**. The capture does not reveal the service operator, feed licensing, backend implementation, database, or bet-placement service. Do not equate this observation with proof that the named host is the original cricket data provider.

## Evidence and confidence

- **Verified in capture:** hostname, request path, method, status, public request parameters where body capture exposed them, response media type/shape, market metadata names, and repeated-request timing.
- **Verified in rendered UI:** match display, score/overs, Match Odds, Bookmaker, session/fancy markets, market tabs, and login/bet-panel labels.
- **Unverified:** field semantics beyond the names and values directly visible, exact frontend mapping for every packed field, upstream supplier, complete protocol inventory, authenticated functions, bet processing, settlement, and persistence.

Network response bodies were captured through browser APIs, not raw packets. The capture tool notes that response-body API results may not equal original wire bytes; one request was unfinished when capture ended. The replay used a clean, unauthenticated profile and reflects only that page state and short time window.

## Observed public API inventory

### `api.1xbetfair.me`

| Method and path | Request | Response observation |
|---|---|---|
| `GET /api/guest/menu` | No query parameters observed | HTTP 200 JSON envelope with top-level `data`, `status`, `error`; `data.menu` is an array of objects with `id` and `name`. |
| `POST /api/guest/event/36361505` | Event ID appears in path. Request body was not exposed by the capture. | HTTP 200 JSON envelope with `data`, `status`, `error`. `data.event` contains `event`, `match_odds`, `book_makers[]`, `fancy[]`, and `markets[]`. Additional `data` keys include market/fancy configuration and odds-key metadata. |

Observed event object fields include `id`, `competition_id`, `name`, `event_type_id`, `open_date`, `in_play`, `status`, `bet_allow`, `bm_active`, and `fancy_active`. The captured event was Pakistan A v Bangladesh A, event ID `36361505`.

The `match_odds` object includes `market_id`, `event_id`, `market_name`, `betting_type`, `min_bet`, `max_bet`, `max_market_profit`, `bet_delay`, `bet_allow`, `bet_allow_in_play`, `volume_multi`, `status`, and `runners[]`. Each bookmaker object includes `title`, limits, delay/allow/status fields, and `book_maker_odds`. Fancy entries expose fields such as `selection_id`, `fancy_type`, `name`, stake/profit limits, `back_rate`, `back_price`, `lay_rate`, `lay_price`, additional price levels, active/suspended flags, and `message`.

`data.market_odds_keys` exposes `market_id`, `is_market_data_delayed`, `status`, `betdelay`, `inplay`, `total_matched`, `version`, `last_updated_time`, `back`, `lay`, `runner_key`, and `skip_keys`. These names strongly indicate a market snapshot/version model, but exact encoding and business meanings should be confirmed before implementing a compatible parser.

The event response also had a top-level `token` field. Its value is deliberately omitted from this report. The request metadata showed an `authorization` header on calls to the odds host; header values are not included.

### `odds.1xbetfair.me`

| Method and path | Request body | Response |
|---|---|---|
| `POST /ws/getMarketDataNew` | `application/x-www-form-urlencoded`; 12 repeated `market_ids[]` fields. One observed value was `9.115982429`. | HTTP 200, `application/json`; array of 12 strings. Each string contains pipe-delimited fields, with observed records including `BOOK_MAKER`, `FANCY`, and market state/limit/quote-like values. The exact column dictionary is not established. |
| `POST /ws/getScoreData` | `application/x-www-form-urlencoded; charset=UTF-8`, `event_id=36361505` | HTTP 200, `text/html; charset=utf-8`; score widget markup, including a rendered score and over summary. |

The returned score-widget HTML contained the class names `container-main`, `team`, `team_name`, `curr_inn`, `run`, `over`, and `match_status`. A captured response rendered Pakistan A `20/1 (3.1)` with CRR `6.32` and Bangladesh A `232/8 (50)` with CRR `4.64`. These differ from another UI snapshot, consistent with live variation, but this alone does not establish authoritative score provenance.

The market response changed between successive polls. The first inspected response included records labelled `Match Odds`-related market ID, `BOOK_MAKER`, and `FANCY`; later responses had small changes in quote/volume-like fields and version-like values. The actual UI showed back/lay prices and amounts. No attempt was made to map every positional field or derive pricing formulas.

## Observed update flow

```mermaid
sequenceDiagram
  participant UI as Browser match page
  participant A as api.1xbetfair.me
  participant O as odds.1xbetfair.me
  UI->>A: GET /api/guest/menu
  A-->>UI: menu JSON envelope
  UI->>A: POST /api/guest/event/36361505
  A-->>UI: event/market metadata JSON
  loop roughly every 0.6 seconds in this capture
    UI->>O: POST /ws/getMarketDataNew (12 market_ids[])
    O-->>UI: JSON array of pipe-delimited market records
  end
  loop roughly every 1 second in this capture
    UI->>O: POST /ws/getScoreData (event_id=36361505)
    O-->>UI: HTML score widget
  end
```

This is the flow observed on initial public page load. It does not prove the origin of the odds/scoring data before it reaches `1xbetfair.me`, nor does it prove that all page states use polling rather than another transport.

## Betting engine: what can and cannot be said

### Observed

- Public UI renders Match Odds BACK/LAY ladders, Bookmaker rows, sessions/fancy-style markets, and W/P, odd/even, and extra-market tabs.
- Guest event JSON includes market-level limits and control fields such as `min_bet`, `max_bet`, `max_market_profit`, `bet_delay`, `bet_allow`, `status`, `back`, `lay`, `version`, and `last_updated_time`.
- Market records update across repeated polls.
- The UI exposes “Place Bet” and “My Bet” panels.

### Unknown

No bet-placement endpoint or request schema was observed. Validation, odds rechecking, liability/exposure calculations, user balance reservation, idempotency, wallet ledger, commissions, bet history, result source, void rules, settlement, and reconciliation remain unknown. Displayed price ladders are not enough to infer formulas: BACK/LAY profit/liability, bookmaker payouts, fancy line settlement, and price rounding require an observed authorized bet or provider documentation. No bet was selected or submitted.

## Architecture view

```mermaid
flowchart LR
  Browser[Logged-out browser]
  API[api.1xbetfair.me<br/>guest menu and event metadata]
  Odds[odds.1xbetfair.me<br/>market polling and score HTML]
  Upstream[Upstream scorer / odds source<br/>unknown]
  Bet[Authenticated bet and wallet services<br/>unknown]
  DB[(Database / cache / queue<br/>unknown)]
  Browser --> API
  Browser --> Odds
  Upstream -. service-side relationship unknown .-> Odds
  Browser -. bet UI exists; API not observed .-> Bet
  Bet -. storage path unknown .-> DB
```

The only established system boundary is the browser-to-service traffic above. Database and backend-module boundaries cannot be derived from these client observations.

## Safe equivalent-system design notes

For an independent implementation, normalize provider feed data into versioned match, innings, ball, market, selection, quote, and market-state records. Keep provider timestamps and raw update references. Fan out current snapshots and ordered changes to clients, with resync after missed sequence numbers. On bet acceptance, validate the authenticated user, open market, current quote/version, stake limits and exposure atomically on the server. Use an append-only wallet ledger and idempotent settlement. These are generic engineering recommendations, not claims about MahadevBook888.

## Scope limits

This assessment documents public endpoints reached by the page without authentication. It does not test the security of those endpoints or attempt to bypass controls. The authenticated bet flow, source-feed contracts, settlement and database require authorized documentation or an explicitly authorized test environment to verify.
