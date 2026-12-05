# Phase 5b report: minimal cricket exchange frontend

## Changes

- `frontend/src/services/cricketService.ts` adds typed exchange book/order
  contracts and calls for book snapshot, open orders, submit with the
  `Idempotency-Key` header, and cancel.
- `frontend/src/components/cricket/CricketBettingModal.tsx` displays backend
  back/lay price levels and available sizes, backend open-order status,
  matched/unmatched amounts, liability, and potential profit. It submits the
  user's selected side/selection/price/stake, disables submit while pending,
  generates a fresh idempotency key for each submission, and shows API errors.
- The modal consumes authenticated SSE events, compares book versions, and
  fetches a snapshot on a detected gap or reconnect. It does not calculate
  liability, profit, odds, matching, or settlement values for the new exchange
  UI. The existing bookmaker bet modal remains present.

## Checks

`npm run build`

```text
> frontend@0.0.0 build
> tsc -b && vite build
vite v8.3.8 building client environment for production...
transforming...
2618 modules transformed.
dist/index.html 0.93 kB (gzip 0.51 kB)
dist/assets/hero-CLDdwZDr.png 13.05 kB
dist/assets/index-CCHN7Mb6.css 149.33 kB (gzip 23.36 kB)
dist/assets/index-BrcYFZxh.js 715.44 kB (gzip 203.44 kB)
(!) Some chunks are larger than 500 kB after minification.
built in 3.64s
```

`npm run lint`: completed with warnings and no reported errors. Warnings include
pre-existing unused imports, effect dependency/state patterns, and the new
modal's existing calculation effect (`CricketBettingModal.tsx:222-223`).

`npm run test:scaling`

```text
countdown uses the sampled server clock offset: pass
polling backs off only while disconnected and resets on reconnect/foreground: pass
bet retries reuse a key until success, then a new submission gets a new key: pass
tests 3
pass 3
fail 0
cancelled 0
skipped 0
```

## Limitations

- The exchange order list, submit, and cancel backend endpoints are not present
  in this workspace, so the open-order and submit UI could not be exercised
  end-to-end. Phase 3b API examples were also unavailable.
- The book request accepts either the current raw snapshot object or the
  standard `{status, data}` envelope. The order list, submit, and cancel routes
  remain unavailable on the backend.
- The current public book response aggregates levels without selection labels.
  The UI therefore presents the returned ladder as supplied and separately
  takes the user's team selection; per-selection book ladders require the
  backend to return selection-specific snapshots.
- No browser-based interaction test was run. Lint warnings were not all
  remediated as part of this phase.
