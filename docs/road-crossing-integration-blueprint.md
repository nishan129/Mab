# Chicken Road 2.0 integration blueprint for SAT

**Decision document · Planning only · Repository snapshot `703f888`**

Evidence includes the supplied 59.44-second mobile recording, a read-only review of SAT, and the publisher's public listing. Deployment settings below describe the repository. No live environment was inspected.

## 1. Recommended approach

**Keep SAT as the account, wallet and transaction authority.** Use the existing React app, FastAPI process, PostgreSQL database, Redis, WebSocket gateway and outbox relay. The observed experience is a personal game surrounded by social information. It does not require a shared countdown, synchronized traffic simulation, separate player balances or another backend.

The first decision is **who supplies the game and determines the outcome**. It changes the integration contract, the work estimate and who can resolve disputed results.

| Product objective | Outcome and presentation authority | SAT responsibilities |
|---|---|---|
| **A. Offer the recorded title** | Use the official provider's authorized client, rules, results and integration protocol. Start with this track if brand and exact gameplay matter. | Launch a scoped session, authenticate callbacks, apply wallet movements once, record bets, reconcile, support disputes and expose SAT history. See [section 4](#4-official-title-integration). |
| **B. Offer an original SAT lane-crossing game** | SAT supplies its own name, art, sounds, approved rules and server-side random outcomes. This track has a complete proposed design below. | Add one internal module and one protected page. Reuse the same financial, identity, history and delivery infrastructure. See [section 5](#5-internal-game-workflow). |

Use **one authority per round**. A provider outage must never switch an outstanding game to a local draw. No supplier API specification, sandbox credentials, distribution agreement or approved SAT mathematics were established in this review. Keep paid play disabled until the relevant track passes its launch gates.

### Architecture at a glance

| Flow | Path |
|---|---|
| Official game | SAT lobby → authenticated FastAPI launch → provider client → signed provider callback → SAT adapter |
| Internal game | SAT lobby → protected React page → authenticated FastAPI command → SAT round service |
| Shared financial transaction | Adapter or round service → PostgreSQL transaction covering wallet, ledger, Bet, result, replay receipt and outbox → acknowledgment |
| Private notifications | Committed outbox → SAT relay → Redis Pub/Sub → SAT WebSocket gateway → owner's open devices |
| Recovery | Browser → authenticated HTTP snapshot → PostgreSQL. A scheduled task resolves overdue internal rounds or reconciles supplier records. |

**Guide for the team** · [Recording](#2-what-the-recording-establishes) · [Existing system](#3-sat-integration-map) · [Official title](#4-official-title-integration) · [Game loop](#5-internal-game-workflow) · [Client](#6-client-and-animation-design) · [Data](#7-postgresql-design) · [Wallet](#8-money-concurrency-and-history) · [HTTP](#9-http-contracts) · [Real time](#10-websocket-and-redis) · [Operations](#11-security-and-operations) · [Delivery](#12-delivery-and-release-gates)

## 2. What the recording establishes

Source file `Screenrecorder-2026-12-20-18-11-13-60.mp4` · 720 × 1600 portrait · approximately 24 fps · audio present. Timestamps are approximate. The logo and finish area are consistent with [InOut Games' Chicken Road 2.0 listing](https://inout.games/game/chicken-road-two). The publisher describes a single-player title and lists 95.5% theoretical return to player (RTP). That listing does **not** establish the recorded operator's configuration, per-lane odds or a return target for SAT.

| Time | Direct observation | Design implication |
|---|---|---|
| 00:00–00:03 | Back, refresh, star-plus and Deposit in an outer bar. Inside, a title, ₹0 balance, menu, live wins and online count. A chicken idles on the left pavement. The nearest covers read 1.01× and 1.03×. | Keep navigation and wallet controls anchored. Treat the starting curb as position zero. |
| 00:03–00:10 | The camera travels horizontally. Dashed dividers and multiplier covers move together. Different cars and trucks travel vertically over the labels. The stake panel stays fixed. | Separate the road's horizontal camera from traffic movement and the controls. Camera movement is possible before a wager. |
| 00:10–00:20 | Increasing multipliers pass the center, including 1.48×, 2.28×, 3.70×, 6.50× and 8.36×. Short names and green rupee amounts rotate and fade. | Treat labels as a versioned schedule. Keep the public feed separate from private play. |
| 00:20–00:27 | 12.08× and 23.24× appear beside the far curb, rope barrier and finish decoration. The online count changes from 2,248 to 2,369 around 00:23. | There is a finite visible endpoint. This is a board preview, with no evidence of an awarded payout. |
| 00:27–00:41 | The camera returns across the same sequence. The starting character reappears near 00:40.5. | Preserve lane identity while panning. Camera position cannot represent paid progress. |
| 00:41–00:59 | The view moves back out and rests around 1.15×, 1.19× and 1.24×. Traffic and the wins overlay continue. The selected difficulty remains Easy. | Allow browsing independently of game state. Avoid network updates for ambient animation. |

**Persistent controls.** The amount field shows 10, flanked by MIN and MAX. The shortcuts show ₹10, ₹50, ₹100 and ₹500. Below them are an Easy dropdown and large green Play button. The video does not establish whether shortcuts add or replace, or the actual minimum and maximum. The viewport occupies roughly 720 × 720 source pixels between the header and controls. About 2½ lanes fit horizontally. Music becomes audible around 00:04–00:05, with occasional passing-vehicle sounds. No reliable bet, win or loss audio was observed.

### Easy board transcription

Thirty distinct multiplier labels in spatial order, normalized to two decimal places and cross-checked on the return pan. These are **display observations only**.

| Visible positions | Multipliers, left to right |
|---|---|
| 1–5 | 1.01× · 1.03× · 1.06× · 1.10× · 1.15× |
| 6–10 | 1.19× · 1.24× · 1.30× · 1.35× · 1.42× |
| 11–15 | 1.48× · 1.56× · 1.65× · 1.75× · 1.85× |
| 16–20 | 1.98× · 2.12× · 2.28× · 2.47× · 2.70× |
| 21–25 | 2.96× · 3.28× · 3.70× · 4.11× · 4.64× |
| 26–30 | 5.39× · 6.50× · 8.36× · 12.08× · 23.24× |

**Evidence boundary.** Across the sampled footage the balance stays at ₹0, Play remains visible and no accepted wager, step, loss, withdrawal of winnings, settlement, history drawer or open selector appears. The footage cannot identify whether the camera was dragged or automatically panned. It cannot show whether traffic timing matters. All step rules, limits, timing, controls after Play, fairness procedures and transactions below are engineering proposals for track B unless identified as supplier requirements.

## 3. SAT integration map

| Layer | Already present in SAT | Integration decision |
|---|---|---|
| Lobby | [GameService](../app/services/game_service.py), [game API](../app/api/v1/games.py), [GameGrid](../frontend/src/components/games/GameGrid.tsx), [App routes](../frontend/src/App.tsx) | Use a distinct game ID, poster and protected route. The grid's fallback opens a [Coming soon dialog](../frontend/src/components/games/GameArenaModal.tsx). An explicit route is necessary. |
| Client | [React 19, TypeScript, Vite, React Router, Tailwind and Framer Motion](../frontend/package.json), [API client](../frontend/src/services/api.ts), [AuthContext](../frontend/src/context/AuthContext.tsx) | Reuse cookie credentials, refresh, account refresh and navigation. Use route-scoped styles and lazy-loaded assets. No new state store or engine is required. |
| API | [Python 3.11+, FastAPI, Pydantic 2, SQLAlchemy 2, psycopg, Alembic](../pyproject.toml), [application assembly](../app/main.py) | Mount one isolated router in the existing app. Keep validation, round commands, rules, accounting and presentation serialization separate. Use the existing synchronous DB session pattern. |
| Identity | [Dependencies](../app/core/dependencies.py), [compliance guard](../app/core/compliance_guard.py), [Mini Roulette eligibility](../app/api/v1/mini_roulette.py) | Derive user identity from the authenticated request. Apply account, guest, age, jurisdiction, exclusion and limit checks as described in section 11. |
| Round design | [Mini Roulette model](../app/models/mini_roulette.py), [service](../app/services/mini_roulette_service.py) and [RNG](../app/services/mini_roulette_rng.py) | Reuse the design of a per-user commitment, hold, receipt and review queue. Its single-spin settlement and twelve-number draw cannot resolve a multi-step game. Leave them untouched. |
| Accounting | [Wallet models](../app/models/wallet.py), [WalletLedgerService](../app/services/wallet_ledger_service.py), [durable commands](../app/services/idempotency_service.py) | The code already supports holds, releases, gross payouts, locking and replay. Use these directly. The older [wallet design note](wallet-design.md) alone is insufficient evidence of current behavior. |
| Reporting | [Bet model](../app/models/betting.py), [history query](../app/services/bet_history_service.py), [live wins](../app/services/live_wins_service.py), [market analysis](../app/services/market_analysis_service.py) | Keep one generic Bet summary per paid round. Detailed steps stay in game-owned data. The generic row already feeds these readers. |
| Delivery | [Outbox repository](../app/repositories/outbox.py), [relay](../app/workers/outbox_relay.py), [gateway](../app/websocket/endpoint.py), [browser socket](../frontend/src/services/websocketService.ts) | Use owner-addressed, post-commit notifications. Keep commands on authenticated HTTP. Reuse the existing connection. |
| Deployment | [Render services](../render.yaml), [Vercel routing](../frontend/vercel.json), [endpoint configuration](../frontend/src/services/endpointConfig.ts), [readiness](../app/core/readiness.py) | Preserve API and gateway origins, database, Redis and monitoring. Add a bounded recovery schedule using the existing worker image for track B. |

**Internal catalog choice.** Suggested ID `road_crossing`, provider `INTERNAL`, route `/road-crossing`, existing category `CRASH` for discovery only. The home API already groups this category. Use an explicit case in the internal catalog, outside the lottery duration registry. Keep it hidden by default, with approved limits and RTP supplied explicitly. Startup seeding must preserve an operator pause. Allow for the 30-second in-process catalog cache on each replica. Enforce wagering status again on the server even if the tile is visible.

**Isolation boundary.** No changes to Aviator's engine, socket, Lua scripts, lottery scheduler, Cricket exchange, Mini Roulette wallet gate, current paytables or cashier rules. The deprecated [generic game session](../app/models/gamesession.py) does not model the proposed lifecycle. No per-game balance, second login or permanent socket session record is needed for internal play.

## 4. Official title integration

The existing [provider routes](../app/api/v1/games.py) return HTTP 501 for launches and 503 for wallet callbacks. The [placeholder schemas](../app/schemas/betting.py) use floating amounts and player IDs. They are insufficient for authenticated financial messages. Keep these routes disabled for other providers. Add a provider-specific adapter inside SAT only after obtaining the signed integration specification.

### Supplier dependencies and launch

1. Obtain the authorized game ID and build, permitted territories and currencies, client hosting or embedding rules, sandbox, approved rules and help text, wallet protocol, signing and key rotation procedure, retry windows, settlement reports and dispute contacts. Verify whether the protocol uses one stake and one gross result, incremental credits, or a different model.
2. Add a distinct catalog entry and protected SAT host page. A proposed SAT endpoint, **POST /api/v1/provider-games/{gameId}/launch**, accepts locale, client type and an idempotency key. Resolve the title from an allowlist, check eligibility and create an opaque user mapping. Return a short-lived launch URL or SDK token, launch ID, expiry and allowed presentation mode. Keep SAT tokens, supplier credentials and raw user identifiers out of browser launch data.
3. Validate the launch host, enforce a narrow frame policy and exact message origins when embedding. Use a supplier-supported redirect if required. The provider handles in-game animation and traffic. SAT owns back, deposit, session exit, balance refresh, recovery and account history. Browser messages never settle money.
4. Persist a pending launch before calling the supplier. Use its idempotent request ID or status lookup to resolve uncertain responses. Do not hold a database transaction across that network call. Reauthorize on resume. Ending a launch prevents new stakes while allowing verified settlements and reversals for previously accepted rounds.

### Proposed adapter contract

These are normalized SAT operations. Actual callback paths, fields, acknowledgments and error numbers must come from the supplier.

| Operation | Required facts and response |
|---|---|
| Balance | Verify the supplier message and scoped player. Return allowed cash in the contracted currency and exact units. |
| Debit | Require merchant, title, player mapping, external round ID, unique transaction ID, currency and exact positive stake. Check active launch, funds, limits and eligibility. Commit debit or reservation with a pending Bet and receipt before acknowledging. |
| Result or credit | Require the linked debit, distinct transaction ID, gross credit or explicit zero-loss result and finality indicator. Apply each authorized movement once. Close only on a definitive final result. |
| Cancel or reversal | Require the original transaction ID and reason. Release a live reservation or compensate a posted amount according to the contract. A prior payout requires a separate reviewed reversal path. Never silently subtract from another wager. |
| Status and reconciliation | Retrieve the stored acceptance and balance snapshot by external transaction ID. Compare transaction totals and round finality to supplier reports. Quarantine unmatched credits, conflicts and late reversals for investigation. |

Verify exact signed bytes, merchant, timestamp and replay protection before any user lookup or financial action. Use transport authentication as specified by the supplier. Bind a pseudonymous player to a single SAT user and currency. Never accept the request's user ID as authorization. Distinguish a valid retransmission from a reused ID with a different economic payload. Honor the supplier's retry semantics for unknown or out-of-order messages.

**Provider-only data.** Keep a launch table with owner, provider, merchant, title, opaque player reference, external session, expiry and state. Keep provider rounds unique by provider, merchant, player, title and external round ID, linked to one Bet. Store an immutable callback journal unique by contracted provider transaction scope with type, normalized request digest, signed-message verification metadata, original transaction link, amount, currency, receipt, ledger references and accepted time. Index unresolved rounds by age and provider. Store credential references only. Persist rejection and reversal evidence under the approved retention policy.

Where a provider expects an immediate debit, use the shared ledger's debit, credit and refund operations. Where a single hold and gross settlement are contractually equivalent, use the hold model in section 8. Never apply both to one stake. Require sandbox certification for duplicate callbacks, zero-payout losses, credit before debit, late finality, partial credits if supported, cancellation, reconnect and reconciliation. **Track A does not use the local game math, step commands or inactivity payout policy below.**

## 5. Internal game workflow

**Proposed rule for player clarity.** Play reserves one stake. A separate Advance action attempts exactly one lane. After each successful crossing, the player can collect the displayed gross return or risk the stake on the next crossing. A collision ends the round with zero return. Clearing the final lane pays automatically. Traffic is visual feedback for a server decision. The player must be told that timing the cars does not change the odds.

### State transitions

| Current state | Command or event | Committed result | Effect on funds |
|---|---|---|---|
| No round | Prepare a commitment for a chosen ruleset | COMMITTED, version 1, signed commitment and expiry | None |
| COMMITTED | Play with valid terms, stake and client seed | ACTIVE at lane 0, Bet created | One cash hold |
| COMMITTED | Expiry or replacement before acceptance | EXPIRED | None, no Bet |
| ACTIVE | Advance succeeds before final lane | ACTIVE at next lane, updated gross offer and deadline | Hold unchanged |
| ACTIVE | Advance fails | LOST, record attempted lane and last safe lane separately | Consume hold, zero credit |
| ACTIVE | Advance clears final lane | FINISHED | Consume hold, pay final gross amount |
| ACTIVE at lane 1 or higher | Cash out | CASHED_OUT | Consume hold, pay current gross offer |
| ACTIVE at deadline | No attempted step, or at least one safe step | REFUNDED at lane 0, otherwise CASHED_OUT with reason TIMEOUT | Release or settle once |
| Funded round | Irrecoverable proof, terms or hold inconsistency | REVIEW_REQUIRED, preserve evidence and block further play | Keep existing hold intact if present |
| REVIEW_REQUIRED | Authorized resolution | Original verified terminal result, or REFUNDED under an approved void policy | Settle or release an active hold exactly once |

Every accepted transition increments the round version. A terminal round accepts reads and exact replays only. Keep the step and any resulting settlement in one transaction. A transaction timeout rolls back an uncommitted action. It is neither a collision nor grounds for an automatic refund.

**Timing proposal for staging.** Give an unpaid commitment 2 minutes, an active round 5 minutes of inactivity and a hard 30-minute lifetime from acceptance. Renew inactivity only after a committed safe step, bounded by the hard deadline and any shorter play limit. Publish the policy before Play and show the actual server deadline. Reading, scrolling, refreshing, sending heartbeats and reconnecting never extend it. Give players at lane zero a Return stake action while no step has been tried.

Under a round lock, compare authoritative server time with the stored deadline. At or after expiry, apply the timeout policy before any new action, even when the scheduled cleanup has not reached the row. A request that encounters an expired funded round returns its committed timeout result. A competing request reads that result. A stale action cannot advance it. Reconnect and logout do not implicitly terminate a wager. Block new risk after an account restriction and resolve existing money through the server-side policy even when the user can no longer log in.

### Mathematics and result integrity

1. **Freeze the terms.** Approve a versioned ruleset per difficulty containing lane count, exact conditional survival probabilities, gross multipliers, minimum, maximum, increments, maximum gross liability, duration rules, payout rounding, currency and algorithm version. Start with one approved difficulty. Show additional choices only when their complete schedules exist. Bind every accepted round to its original ruleset.
2. **Validate the economics.** If the conditional safe probability on lane j is pⱼ, the chance of reaching lane i is the product p₁ through pᵢ. For a fixed target i, theoretical gross return per unit staked equals that survival probability times the actual rounded gross payout divided by stake. Check every allowed cash-out point, stake granularity, finish, automatic exit and permitted stopping strategy. Test the best available strategy as well as common ones. Model outstanding liability and variance. Display labels alone cannot determine the probabilities.
3. **Use exact units.** Represent INR stakes and payouts in integer paise, and multipliers in basis points where 10,000 means 1.00×. Proposed gross payout is the whole-paise floor of stake times multiplier divided by 10,000. Publish this rule. Reject a stake whose maximum scheduled return exceeds limits before funding. Do not clip an accepted win. Match quoted and paid amounts exactly. Require a positive first-lane profit after rounding for every allowed stake to avoid a zero-net win being classified as a loss in SAT history.
4. **Commit before acceptance.** Adapt the Mini Roulette pattern with a game-specific protocol and keys. Generate a fresh secure server seed per round, encrypt at rest and bind its signed public commitment to the round ID, unique nonce, rules hash, algorithm and expiry. Accept a bounded client seed after commitment. Persist the binding before resolving a step. Use established cryptographic libraries already present in the runtime. Declare direct dependencies explicitly during implementation.
5. **Resolve only the requested next lane.** Use a reviewed deterministic HMAC-SHA256 draw bound to the game, protocol, round, nonce, rules hash, fixed client seed and lane index. Map it without bias to the approved integer probability denominator using rejection sampling. Use stable canonical encodings and fixed test vectors. Exclude clock, stake, available funds, player profile, animation, action ID and retry count from randomness. Never let a retry redraw a lane. Keep all unplayed outputs private while the round is open.
6. **Prove and recover.** Recompute and validate the step evidence before settlement. After finality, give the owner a signed receipt with the original commitment, revealed round seed, client seed, nonce, rules version and hash, attempted lanes, outcome, financial totals and signing key ID. Retain historical verification keys and encrypted backups. Never expose live seeds in API bodies, Redis, outbox, analytics or logs. Quarantine missing keys or inconsistent proof. Restoring the original result takes precedence over any discretionary void.

Require a separate game-math review, deterministic replay, independent statistical checks and any applicable testing or certification before funded play. A fairness receipt alone does not establish acceptable odds or operating permission.

## 6. Client and animation design

| Surface | Proposed behavior |
|---|---|
| SAT shell | Protected, lazy-loaded page with back, safe refresh, deposit navigation through the existing cashier, available cash and menu. A favorite star is optional. Hide it unless persistence is defined. Preserve current navigation everywhere else. |
| Road and camera | Render an original responsive world using Canvas 2D with DOM controls, or a small set of transformed SVG layers. Start with Canvas 2D for sprites and DOM for controls and readable labels. Use logical lane coordinates, clamp scrolling to curbs, cull offscreen vehicles and preserve focus on resize. Support horizontal drag, keyboard browsing and a return-to-player control. |
| Idle scene | Subtle character idle motion, lane-bound traffic at varied speeds and intervals, scenery and finish marker. Use independent decorative randomness. Allow preview without obtaining a funded session. Avoid implying that a gap in traffic predicts a safe step. |
| Bet panel | Keep MIN, amount input, MAX, configurable presets, difficulty and Play reachable above the safe area. Proposed presets replace the amount. MAX is the lowest of available cash, allowed stake and exposure cap rounded down to a legal increment. Explain disabled controls and insufficient funds. Never silently increase the stake. |
| Active play | Freeze amount and difficulty. Show held stake, last safe lane, next multiplier, current gross offer and time remaining. Distinguish Advance from Cash out ₹amount. At lane zero offer a return of the unplayed stake. Require a deliberate press for each risk. Never queue a second step during a request. |
| Result and history | Show cash-out, finish, collision, timeout, refund or pending review with the round reference. Separate stake, gross returned, refund and net gain or loss. Allow receipt review and an explicit new play. No automatic rebet. |
| Help and preferences | Rules, odds, available limits, rounding, expiry policy, responsible play, audio controls, reduced motion, history and proof. Persist only non-sensitive preferences locally. Use original or appropriately licensed graphics and sound. |

**Animation sequence.** Indicate input immediately. Keep the board neutral until the command response confirms the outcome. For a safe step, animate a short hop and landing, then ease the camera to center the next decision. For a collision, align one vehicle with the attempted lane, mark the failed crossing and show the settled loss. A finish or cash-out reveals the exact confirmed return. Initial timing targets are 250–350 ms for a hop and 300–500 ms for the camera, with overlap. Reduced motion can update instantly. Animation callbacks never trigger settlement.

**Performance and accessibility.** Use a single animation clock, pooled sprites, decoded assets, a capped device-pixel ratio and no React state updates per video frame. Aim for 60 fps on reference phones and at least 30 fps on the low-end target. Pause rendering and sound when hidden. On resume, resync first and render the latest safe position without replaying old effects. Provide text equivalents, visible focus, large separated touch targets, a non-color status cue and screen-reader announcements for decisions and payouts. Unlock audio on user interaction and support mute. Test small Android portrait, iOS safe areas, a soft keyboard, landscape and desktop.

**State ownership.** A page controller owns the last confirmed snapshot, selected input, pending command identity and recovery state. A renderer consumes that snapshot. It cannot calculate authoritative balances or odds. Keep draft values separate from accepted terms. After navigation, an unanswered request or a second-tab update, restore from the server before enabling risk.

## 7. PostgreSQL design

Use additive Alembic migrations in the main database. The following are proposed logical relations for track B. Use SAT's user and wallet key types, UUID round IDs, UTC timestamps, exact numeric types and restrictive deletion for financial evidence. Match the repository's UTC storage convention and serialize timestamps with a UTC offset.

| Relation | Principal fields | Constraints and indexes |
|---|---|---|
| `road_rulesets` | ID, difficulty, version, canonical terms, hash, RNG protocol, approved RTP, approver, approval and effective times | Unique difficulty and version, unique canonical hash. Immutable once in use. Validate ordered lanes, probabilities, multipliers and bounds at approval. |
| `road_rounds` | ID, user, ruleset ID and hash, status, version, currency, stake, last safe lane, last attempted lane, gross offer, gross paid, refund, reason, Bet ID, hold ID, commitment, nonce, encrypted seed and key reference, client seed, creation, acceptance, expiry and settlement times | Foreign keys to user, rules, Bet and hold. Unique non-null Bet and hold links, unique nonce. One unresolved row per user across COMMITTED, ACTIVE and REVIEW_REQUIRED via a partial unique index. Index owner with descending creation time and ID, plus due status, expiry and ID. |
| `road_actions` | Round, resulting version, type, actor class, requested version, command reference, attempted lane, safe or collision outcome, multiplier, offer, timestamp, evidence digest | Append only. Unique round and resulting version. Unique round and attempted lane for resolved advances. Allow one terminal transition. Retain action order for replay, including timeouts and voids. |
| `road_resolutions` | Round, outcome, settlement cause, stake, gross, refund, receipt, signature key ID, ledger references, optional review case, reviewer and decision time | One terminal resolution per round. An open review is recorded in actions and the existing audit trail. Prevent multiple financial resolutions. |
| Existing `bets` | One row for each accepted round with game ID, name, type, provider, round number, selected difficulty, stake, status, timestamps, actual net, gross, refund, result and multiplier | Reuse the existing per-user idempotency constraint with a short game-prefixed round reference. Retain a unique Bet link in the round. Never create a Bet per step. |
| Existing financial and delivery tables | `wallets`, `wallet_holds`, `wallet_ledger`, `idempotency_records`, `outbox_events`, `audit_logs` | Reuse constraints and journals. Add only the game-specific ledger types and required configuration. No duplicate financial journal. |

**Enforceable invariants.** Unpaid commitments have no hold or Bet. Every funded round has one of each. Lane zero carries no cash-out offer. Safe lanes advance by one and cannot exceed the pinned lane count. A failed step preserves the previous safe lane. All funds are nonnegative except a signed net result or ledger delta. A loss pays zero. A refund equals the stake and has zero payout. Terminal rows require a settlement time. Use database checks for local conditions and transactional validation plus reconciliation for cross-table conditions.

**Operational data.** Track rules activation separately from immutable terms. Use durable platform records for accountable session limits and aggregate risk reservations where available. If no shared authoritative source exists, add an approved per-user activity window and exposure control before enabling the corresponding limit policy. Presence, page visits and browser login times are insufficient to enforce these controls. Keep unpaid expired commitments out of betting history. Agree retention and archival with compliance for actions, proofs, idempotency records, callback evidence and audit logs. Never prune unresolved evidence.

## 8. Money, concurrency and history

### One stake and one terminal decision

Use **cash only** for the initial internal release, consistent with Mini Roulette. SAT's total balance includes cash plus bonus. Read locked `cash_balance` for wagering and show qualifying cash explicitly. Preserve all other buckets, withdrawal logic, turnover, VIP and promotion rules. Agree whether this game contributes to lifetime statistics, turnover or rewards before activation. Any approved contribution must occur once, with a documented reversal policy.

Use integer paise at the domain boundary. Convert to exact two-decimal Decimal rupees at the wallet and generic Bet boundaries. Define `ROAD_RESERVE`, `ROAD_SETTLE` and `ROAD_RELEASE` in the wallet entry registry and expand the existing database check without losing any prior allowed type. The [Mini Roulette migration](../alembic/versions/bf3d902a6174_mini_roulette_core.py) illustrates that dependency. Explicitly select the new entry types because the hold service defaults include withdrawal types. Reference each operation by `ROAD_ROUND` and the round UUID. Use short deterministic operation keys that leave room for the service's suffixes and 100-character transaction ID.

| Transition | Main Wallet movement | Bet projection |
|---|---|---|
| Play, stake S | Hold transfers S from cash to frozen_game | PENDING, stake S |
| Safe intermediate step | No balance movement | Still PENDING |
| Cash out or finish, gross G | Settle consumes S from frozen_game and credits G to cash | SETTLED, gross G, net G − S |
| Collision | Settle consumes S from frozen_game with no credit | SETTLED, gross 0, net −S |
| Unplayed return or approved void | Release transfers S from frozen_game back to the source cash bucket | CANCELLED, refund S, net 0 |
| Under review | Do not perform a new movement until verified | PENDING with review detail in the game view |

**Worked example.** With ₹100 available cash, ₹0 previously frozen and a ₹10 stake, Play leaves ₹90 cash and ₹10 frozen. A confirmed 1.48× offer means ₹14.80 gross. Cashing out leaves ₹104.80 cash, ₹0 frozen and a ₹4.80 profit. A collision instead leaves ₹90 cash and ₹0 frozen. An authorized return of the unplayed stake restores ₹100. These are three mutually exclusive outcomes. Neither the reservation nor the stake is added to the gross payout again.

### Command transaction

1. Authenticate and authorize the owner. Require an idempotency key for every mutation. Use [execute_idempotent](../app/services/idempotency_service.py) in durable mode with a bounded command type. Include the round ID from the path, intent, expected version and normalized inputs in the request fingerprint. The helper owns the commit. The operation must never commit independently.
2. Look up completed commands before applying current-version or wagering-pause checks. Return the original result for the same command. A reused key with different terms is a conflict. Use a new key only for a genuinely new choice. Keep a separate immutable financial operation reference independent of the browser's request key.
3. Lock the game state, then existing Bet and hold rows in stable order, then the wallet. Acquire any shared exposure locks in one documented order across callers. Call `WalletLedgerService.lock_for_user` to refresh the wallet preloaded by authentication before testing funds. On the first Play a new hold is created under that wallet lock. On completion lock and verify the existing hold first. This follows the project's lock rules and [PostgreSQL's lock-order guidance](https://www.postgresql.org/docs/current/explicit-locking.html).
4. Recheck owner, expiry, status, version, terms and eligibility. For a funded step verify the hold's owner, wallet, amount, reference and ACTIVE status. Check available limits before accepting risk. Resolve the next action exactly once. On terminal outcomes verify the original evidence, settle or release and update the Bet. Never accept a caller-supplied return, lane result or balance.
5. Flush the action, round, wallet changes, resolution when applicable, deduplicated outbox event and compact replay response in the same transaction. Respond after commit. A failed transaction leaves no partial settlement. Handle a proof mismatch as a committed review transition without paying. If an exception forced a rollback, re-lock and validate in a separate recovery transaction before flagging.
6. Competing Advance and Cash out requests with the same expected version serialize. Only one may change it. The loser gets a conflict and reloads. A delayed retry must never silently cash out a different offer. Use short lock and statement timeouts, bounded retry with jitter on transient database errors, and the original command key. A network timeout means the outcome is unknown until recovered.

### History and reporting

The [account API](../app/api/v1/bets.py) exposes **POST /api/account/bets/hist** and **/hist2** with status, page, pageSize and timeRange filters. The existing [history page](../frontend/src/pages/HistoryPage.tsx) reads the unified view. Use a single non-cricket Bet with the round UUID as issue number. The generic history query converts positive net into WIN, a settled loss into LOSS and CANCELLED into REFUNDED. The existing admin transaction view recognizes CANCELLED. Do not introduce a second union for the game.

The detailed game view should show local display time, UTC receipt time, difficulty, stake, attempted lane, last safe lane, confirmed return, net, refund, result reason and proof. The game-specific history endpoint uses a descending creation time and ID cursor. Show only accepted wagers. A later support adjustment references the original round and append-only audit record. Never overwrite an original paid outcome to make a report agree.

## 9. HTTP contracts

Proposed internal base **/api/v1/road-crossing**. Use the existing `api.ts` credentialed client and strict Pydantic schemas. Reject unknown properties. Derive identity from SAT. All private responses use no-store caching. Dates are ISO 8601 UTC, identifiers are opaque strings, version and lane indexes are integers, and money fields ending in `Minor` are integer paise within safe JSON integer range. Return currency explicitly. Mutations require **Idempotency-Key** of 1–128 characters, preferably a UUID.

| Method and relative path | Request | Successful response in SAT's data envelope |
|---|---|---|
| GET /config | Authenticated player | Availability, reason, currency, server time, effective rulesets per difficulty, hashes, lane count, multipliers in basis points, disclosed odds, limits, increments, presets, payout cap, timeout policy and proof key IDs |
| GET /state | No client user ID | Current eligibility, available cash, wallet version, server time, active or review round if present, latest accepted round summary and permitted actions. A read causes no wager. |
| POST /commitments | Difficulty and displayed ruleset ID. For replacement, supply the prior unpaid round ID and expected version. | Round ID, version, nonce, signed commitment, hash, public key ID, expiry. Return an existing compatible commitment or expire and replace the identified unpaid one atomically. Never replace a funded round. |
| POST /rounds/{id}/play | Expected version, ruleset hash, stakeMinor, INR and a client seed of 16–128 printable ASCII characters | Accepted snapshot with hold amount, lane 0, deadline, available cash and wallet version. The user acknowledges current terms before submission. |
| POST /rounds/{id}/advance | Expected version only | Updated snapshot with attempted lane, SAFE or COLLISION, last safe lane and offer, or the complete terminal result and financial totals |
| POST /rounds/{id}/cashout | Expected version only | Terminal snapshot with CASHED_OUT, gross paid, net, settlement time, balance and receipt reference |
| POST /rounds/{id}/return | Expected version | REFUNDED only at lane zero before any step, otherwise conflict |
| GET /rounds/{id} | Owner-scoped ID, including after terminal settlement | Most recent snapshot and ordered public action history. Include the pinned schedule for recovery after a rules change. |
| GET /rounds/{id}/proof | Owner-scoped terminal round | Signed proof and immutable terms or an explicit proof-pending or review response. Never reveal a playable seed. |
| GET /history | Opaque cursor, limit 1–50, optional status | Owner-only summary items, next cursor and hasMore |
| GET /admin/reviews | Authorized reviewer, cursor and bounded limit | Unresolved case IDs, age, reason code, round and hold references. Exclude raw secrets. |
| POST /admin/rounds/{id}/resolve | Expected version, approved decision, case ID and reason, independently verified authorization | Replayed verified decision or policy-approved release, receipt and audit reference. No arbitrary multiplier, credit or replacement draw. |

**Common round snapshot.** Include roundId, version, status, reason, rulesetId, rulesHash, difficulty, currency, stakeMinor, lastSafeLane, attemptedLane, currentMultiplierBps, nextMultiplierBps, cashoutMinor, grossPaidMinor, refundMinor, netMinor, availableActions, serverTime, expiresAt and settledAt. Use null for inapplicable or unresolved amounts. A zero cash-out offer is different from a zero-payout loss. Include a wallet snapshot on financial changes. Restrict internal evidence, reviewer identity and secret material to appropriate roles.

**Errors and recovery.** Preserve [SAT's response convention](../app/core/exceptions.py). A success has application status 200, message and data. Some domain failures use HTTP 200 with a non-200 application status. The existing HTTP exception handler also emits real HTTP error statuses. Respect both. Supply stable messageCode values for the new domain errors and structured data where available.

| Condition | Proposed handling |
|---|---|
| Expired login or restricted account | HTTP 401 with the existing refresh path, or app status 8 for an account hold. Clear old session state on logout. Do not auto-place a new bet. |
| Invalid input, insufficient cash or invalid stake increment | SAT validation error or app 400, explain the constraint, no committed movement |
| Ineligible account, guest or excluded jurisdiction | Deny risk with a safe reason. Return the same 404 for missing and foreign round IDs to authenticated callers. |
| Version, active-round, changed terms or key conflict | 409, fetch current state. Ask for a fresh decision if the amount or offer changed. Never silently reprice. |
| Rate limited, paused or dependency unavailable | 429 with a retry window, or 503 with availability reason. Preserve dedicated capacity for reads, cash-out, release and settlement. |
| Lost response, disconnect or server error | Disable conflicting actions, recover by round ID and version, then retry only the identical unresolved command. Show pending until confirmed. |

The existing [command-key helper](../frontend/src/services/commandIdempotency.ts) remembers keys in memory. For recovery across reloads, keep minimal user-scoped pending intent metadata in session storage, including key, action, round and expected version. Preserve exact non-secret retry inputs only as needed. On account change clear it. Reconcile before resubmitting. A replayed snapshot is historically accurate and may be older than the current state.

**Example of a lost response.** A player has ₹10 held on round R at version 6. Advance with expected version 6 commits a safe crossing at version 7 but the phone loses the response. On reconnect the client requests R, sees version 7 and shows the new offer. It must not send Advance again with version 7. If it needs the original response, it resends the original version 6 payload with the original key. A second tab requesting Cash out against version 6 gets a conflict and must show the new offer before a fresh choice.

## 10. WebSocket and Redis

**Delivery path.** A successful transaction writes the result and an outbox row. The existing `sat-outbox-relay` publishes to `sat:websocket:events`. The generic gateway forwards to that user's connections. The originating browser can render the confirmed HTTP response immediately. It does not wait for the notification.

Use the existing authenticated **GET /api/ws-ticket** and **/ws** connection through `websocketService.ts`. The ticket is single-use with a 60-second lifetime. Keep INIT, heartbeats, capped reconnect backoff and the `realtime-resync` event. The current generic socket handles initialization and heartbeat messages. It needs no new financial command channel, room subscription or per-frame broadcast.

| Proposed event | Target and minimum data | Consumer behavior |
|---|---|---|
| ROAD_ROUND_CHANGED | Mandatory owner ID in the relay envelope, eventId, roundId, version, change kind and deadline | Ignore duplicates and older versions. A different tab fetches the newer snapshot. A missed version forces a state refresh. |
| ROAD_ROUND_RESOLVED | Same owner, eventId, roundId, version, terminal reason and wallet refresh hint | Settle the view from the authenticated snapshot, update history, refresh the account once. |
| ROAD_REVIEW_CHANGED | Same owner, roundId and version, safe status | Disable new risk and show an appropriate support reference. |

Keep events small and scoped. Use a unique outbox deduplication key per round, version and event type. Add explicit game-specific producer support because the repository's default for unknown event types is false. Reject an absent owner before enqueueing. The [gateway manager](../app/core/websocket_manager.py) treats a missing user ID as a broadcast.

**Wallet ordering.** SAT already emits `UPD_BALANCE` for some games. The current AuthContext handler applies incoming amounts without checking the version, and the wallet version derives from the row update timestamp. For this integration, use an owner-only invalidation on reserve, settlement or release and a narrowly scoped account refresh listener, including in other tabs. Avoid publishing old absolute amounts into that handler. Keep active-page cash based on the latest authorized state. Coalesce concurrent refreshes and discard older responses. Keep existing games' wallet handlers and the Mini Roulette-specific gate intact.

**Reliability.** The relay retries and can publish a duplicate if interrupted after publication. [Redis Pub/Sub](https://redis.io/docs/latest/develop/pubsub/) can lose messages for disconnected clients. SAT already deduplicates recent event IDs. Also enforce round versions and refresh on reconnect, foreground, uncertain commands or a gap. When the socket is down, poll the active round after 1, 2 and 4 seconds, then at a jittered 5–10 second interval while visible, with a check at the deadline. Stop on finality. No financial truth depends on delivery.

### Cache and presence policy

Prefix proposed keys with environment and game. TTLs are initial tuning values. Use the [shared runtime cache](../app/services/runtime_cache.py) only for data that tolerates its process-local fallback.

| Data | Proposed key suffix and lifetime | Correctness rule |
|---|---|---|
| Immutable public terms | `road:rules:{hash}`, 1 hour | New version means new key. Resolve active status and enforce limits at the database boundary. |
| Masked settled wins | `road:wins:v1`, 3–5 seconds | One bounded snapshot per cache window. Invalidate after confirmed settlement when practical. Hide on failure. |
| Optional online estimate | `road:presence`, sorted set of pseudonymous distinct accounts with last-seen score | Authenticated, visible page renewal every 20 seconds, prune after 60 seconds, expire idle set after 2 minutes. Count each account once across tabs. Hide if stale. |
| Request protection | `road:limit:{actor}:{action}`, short atomic windows | Separate read, commitment, risk and cash-out budgets. Never substitute a process-local counter for a mandatory distributed control. |
| Wallet, active decisions, outcomes, proofs and idempotency | No authoritative Redis copy | Read and lock PostgreSQL. Exclude live seeds, supplier credentials and raw account data from these keys. |

For the overlay, reuse [SAT's live-wins service](../app/services/live_wins_service.py) and [WinnerTicker pattern](../frontend/src/components/home/WinnerTicker.tsx). The existing **GET /api/live-wins** snapshot and **/api/live-wins/stream** feed combine games and show masked positive net profits. Label them as platform-wide if used. For a game-only display, filter by game ID before limiting and cache the bounded projection. The current SSE implementation rereads the database per subscriber every two seconds. Avoid opening one extra stream per player at scale. Rotate real entries locally from a shared snapshot. If presence is approved, add a rate-limited **POST /presence** with a server-derived identity and aggregate-only response. Treat this ephemeral heartbeat as a non-financial, naturally repeatable update. Never fabricate winners or online totals.

## 11. Security and operations

### Controls required before real funds

- **Eligibility.** Reuse `get_current_user`, existing account status and self-exclusion checks. Require an active non-guest user and the applicable verified age, location, identity and permitted-market evidence for new risk. [SAT's user model](../app/models/user.py) defaults age_verified to true. The current jurisdiction helper accepts a missing state. Treat both as gaps in evidence. Fail closed for this title when required evidence is unknown. Have the operator's compliance team approve the applicable game, markets, controls and responsible-play terms before enabling wagering.
- **Risk and limits.** [ResponsibleGamblingLimit](../app/models/compliance.py) has daily loss and session time fields. Their presence does not establish atomic enforcement. Include unresolved stakes and all applicable game activity in a consistently defined daily window. Reserve the possible loss alongside the hold and replace it with actual loss or release on finality. Enforce time across reconnects, tabs and devices. Test simultaneous wagers in other games. If a required platform-wide limit cannot be enforced without changing another game, keep paid launch gated and track that as a separate platform dependency.
- **Exposure.** Set per-stake and gross-return limits, per-player unresolved limits, and a total outstanding liability budget. Use durable reservations under the shared risk policy. Reject new risk before acceptance if capacity is exhausted. Do not reduce accepted returns or alter results based on exposure.
- **Authorization.** Apply object ownership to every read, command, receipt and callback mapping. Enforce the admin dependency, separate reviewer permission and a second approval for exceptional monetary resolutions. Record actor, case, reason, before and after states, correlation ID and timestamps in SAT's audit log. Never allow an operator to choose a winning lane. Follow [OWASP's authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html).
- **Transport and session security.** Preserve existing cookie-origin protection and exact CORS origins. Require HTTPS and WSS, ticket checks, socket-origin checks, session expiry and revocation handling, bounded payloads and connection limits. Verify long-lived session invalidation during staging. Send only minimal private hints on the socket. Redact query tickets, credentials, private seeds, phone numbers and provider payloads from logs. See [OWASP's WebSocket guidance](https://cheatsheetseries.owasp.org/cheatsheets/WebSocket_Security_Cheat_Sheet.html).
- **Secrets and data.** Use the existing managed secret distribution mechanism with separate purposes for provider authentication, seed protection and receipt signing. Keep versioned key references, controlled rotation and backup recovery. Separate staging from production, including Redis Pub/Sub infrastructure where the existing channel name is shared. Verify cross-environment isolation explicitly.

### Recovery and failure handling

The internal game needs a **bounded expiry sweep**, independent of the browser. Use an additional once-per-minute Render cron invocation of the same SAT image and maintenance framework with a small pool, wall-time budget and bounded batches. This is an operational job. It has no public API or game clock. Leave the lottery cron and Mini Roulette recovery loop alone. Use the identical deadline policy in the HTTP command handler for precise enforcement. The sweep can post the final balance later than the logical deadline.

Select due IDs using the status and expiry index. Claim work with short row locks and skip locked rows. Process each round in its own transaction, re-read its status and deadline under lock, use deterministic settlement references and release the lock promptly. Measure overdue age and throughput. A repeated sweep must be harmless. If measured volume exceeds the minute schedule, run the same bounded handler under the existing worker runtime, with independent heartbeat and DB budget. Track A instead needs supplier status and report reconciliation on the agreed cadence.

| Failure or race | Expected outcome and recovery |
|---|---|
| Double tap, two API replicas, request retried after token refresh | The durable command receipt and round version select one transition. Replayed calls return the existing receipt. A different key against stale state cannot move funds. |
| API exits before commit or after commit before replying | Before commit, roll back all changes. After commit, recover via state, round lookup or replay. Test both interruption points. |
| Advance and expiry worker compete | Evaluate the exact deadline under the same lock. A committed step may update the deadline. A committed timeout closes the round to further steps. |
| User loses connectivity, closes the tab or changes device | Retain the funded round. Resume from PostgreSQL. Never require a browser animation, session cookie or future login to resolve a hold. |
| Redis, gateway or outbox outage | Stop new risk when required controls or deployment readiness are unavailable. If the API and DB remain reachable, keep eligible resolution and reads available. Queue committed events durably. Recover by HTTP. Inspect and redrive failed outbox entries after repair. |
| PostgreSQL unavailable or commit result uncertain | Stop taking bets. Do not speculate on balances. Restore service, determine the committed receipt and drain due resolutions. If an outage affects fairness, follow the disclosed incident policy and preserve evidence. |
| Missing proof, unsupported rules version, invalid hold or inconsistent ledger | Freeze only the affected round and alert support. Pause new stakes for a systemic issue. Reconstruct from original evidence and reconcile before deciding a remedy. Never generate a replacement draw. |
| Provider unavailable | Stop new launches, retain accepted callbacks and process valid pending financial messages. Reconcile with supplier statement and status API before any compensation. |

### Capacity, monitoring and reconciliation

**Size for player commands.** In an illustrative load test, 1,000 active players taking one action every 3 seconds generate about 333 commands per second before launches, reads or retries. With one outbox row per action, the relay must sustain at least that incremental rate alongside existing traffic. Actual capacity needs measurement. Track writes, backlog, history queries and wallet contention independently. Start with owner-only invalidations and bounded payloads. Scale the API and gateway separately. Scale relay consumers using existing skip-locked claiming only after measuring shared load.

**Connection budget.** The repository's [capacity test](../tests/test_production_readiness_budget.py) budgets 28 configured connections and 53 in its proposed scaled fleet. An extra single-slot cron raises those assumptions to 29 and 54 if everything else remains unchanged. Include migration, overlapping deployments, other consumers, reserve and failover headroom. Confirm actual database limits and update the capacity model during implementation. The [production-readiness document](production-readiness.md) describes sizing scenarios. Validate them against the deployed service.

| Signal | Proposed initial acceptance criterion or alert |
|---|---|
| Money | Zero duplicate movements, missing terminal resolutions, unauthorized payments or unexplained per-round discrepancies. Page immediately and pause new stakes on any confirmed breach. |
| API | At approved peak load, target p95 below 300 ms for internal Advance and 500 ms for Play and Cash out, measured server-side. Track p99, error classes, DB checkout and lock time separately. |
| Real-time delivery | Target p95 commit-to-gateway below 1 second. Investigate oldest pending outbox age above 5 seconds, any failed row or a sustained rise in reconnects. |
| Expiry and reviews | Alert when a funded round is more than 2 minutes overdue, a sweep is missed twice, a review case exceeds its SLA or a receipt fails verification. |
| Economics | Monitor accepted stakes, gross returns, net, refunds, liability, abandonment and realized RTP by approved ruleset and sample size. Investigate drift with independent review. Never tune individual results. |
| Existing services | Benchmark current game and wallet latency before rollout. Pause ramp if other games exceed their agreed service objectives. |

Reuse Sentry, structured logs and [worker metrics](../app/workers/metrics.py). Correlate request, round, version, ledger operation and event IDs. Keep high-cardinality identifiers out of metric labels. Publish dashboards separately for private state delivery, social overlays and financial correctness.

**Reconciliation.** Reuse [wallet maintenance](../app/workers/maintenance.py) and `WalletLedgerService.reconcile`. It scans bounded wallet pages, so monitor coverage. Add a game-specific discrepancy report comparing round, action, hold, ledger, Bet, receipt and outbox. Every pending stake must map to one active hold, and every closed round must have zero remaining reservation. For each closed round, cash delta equals gross paid plus refund minus stake. Compare the game's contribution to frozen funds by reference because other games can share the same bucket. Compare daily accepted count and amounts with the preceding open balance, day-end open exposure, final results and authorized reversals. Require a provider report match for track A. Investigation and compensating entries require audit. A report never edits balances.

## 12. Delivery and release gates

### Phased roadmap

| Phase | Work and dependencies | Exit criteria |
|---|---|---|
| 0 · Product decision | Product, compliance and operations choose the official supplier or original SAT game. Obtain provider terms or approve the rulebook, full odds, payout units, limits, timeout, refunds, eligibility and assets. Obtain a funded example in an authorized sandbox for product comparison. | Named outcome authority, no unresolved monetary semantics, supported markets and owners recorded. |
| 1 · Contracts and data | Backend and platform define schemas, state transitions, review authority, ledger mapping, replay behavior, flags, cache isolation and capacity. Prepare additive migrations and a compatible disabled release. | Reviewed API and data contracts, single migration head, staging upgrade and rollback rehearsal, no existing game behavior changes. |
| 2 · Transaction path | Track A integrates sandbox launch and authenticated wallet callbacks. Track B builds the versioned rules, commitment, commands, hold lifecycle, expiry, proof and review workflow. Use synthetic balances only. | Deterministic scenarios and concurrent PostgreSQL tests pass. No orphan holds or duplicate credits. |
| 3 · Client and recovery | Add the isolated catalog path, host or original renderer, amount controls, account refresh, receipts, history, private notifications and optional real-data overlays. | Verified small-screen use, accessibility, reconnect, multi-device and paused-service behavior. Every shown outcome agrees with its receipt. |
| 4 · Readiness | Security review, math or provider certification, reconciliation, backup and key restore, failure injection, capacity testing, alert exercises and support training. | Independent sign-off, agreed latency and recovery targets met, verified ability to pause new stakes and finish existing ones. |
| 5 · Controlled release | Dark deploy, staff-only noncash tests, approved low-exposure cohort, then staged increases such as 1%, 5%, 25% and full access. Keep the social feed separately switchable. | Each stage has sufficient observations and a clean reconciliation cycle. Roll forward only when errors, exposure and existing games remain within limits. |

### Deployment sequence

1. **Before deployment**, confirm PostgreSQL backups, point-in-time recovery, restoration of encrypted commitments and historical keys, Redis isolation, provider allowlists as applicable, real pool limits, existing game performance and a tested rollback artifact.
2. **Expand the schema once** through the current `sat-api` Render pre-deploy migration mechanism. Keep prior ledger values valid. Bound lock waits and rehearse validation on production-sized data. Register the new models with SAT metadata. Keep the catalog hidden and wagering off.
3. **Coordinate API and gateway releases.** [Database readiness](../app/database.py) checks the exact Alembic head. A previous image can fail readiness after a new migration. Stage a compatible, flag-off build carrying the same migration head for fallback. Rehearse the transition with the gateway, workers and API together, avoiding restarts into incompatible images. Check both `/health` and `/readyz` on API and gateway and inspect relay heartbeat, migration state and Redis connectivity.
4. **Enable recovery and delivery first.** Start and verify the bounded sweep or provider reconciliation, outbox producer and relay. Keep the new job's failure local to this game's availability. Do not add it as a global readiness dependency for unrelated games.
5. **Deploy the frontend** using the existing Vercel SPA and configured API and gateway origins. Check protected navigation, deep links, refresh, cookies, origin allowlists, asset caching and login recovery. Enable visibility only when the matching server and UI are available.
6. **Enable paid play separately.** Suggested controls are catalog visibility, new-stake acceptance, additional risk, outbox production, presence and cohort or exposure caps. Prefer a database-backed operating status for an immediate pause across replicas. Require active recovery and approved configuration before opening.
7. **Rollback by draining.** First disable new launches and stakes. For a risk incident also disable further advances while preserving verified cash-out, unplayed returns, pending provider settlements, history and recovery. Keep an accessible resume route for outstanding wagers. Reconcile and drain all funded rounds or assign reviewed cases, then revert presentation or deploy the compatible disabled build. Preserve transactions, proofs and outbox rows. Never downgrade a ledger constraint that would reject committed history.

### Acceptance tests for the future implementation

| Test group | Minimum evidence |
|---|---|
| Visual and interaction | Preview both curbs, verify all approved labels, drag without betting, change difficulty before funding, test preset and MAX semantics, zero funds, animation cancellation, reduced motion, backgrounding and independent audio preferences. |
| Game rules | First-step loss, middle loss, cash-out at each lane, final success, expired commitment, lane-zero return, exact deadline, late recovery and ruleset replacement during play. Verify exact paise, replay vectors, boundary probabilities and gross caps. |
| Financial integrity | Same-key same payload and changed payload, different keys at one version, concurrent spend with withdrawal and another game, simultaneous return and advance, duplicate sweeps, insufficient cash with bonus available, repeated admin resolution and failures at transaction boundaries. |
| Access and delivery | Foreign IDs, revoked or expired sessions, self-exclusion mid-round, absent eligibility data, origin and ticket checks, private message routing, lost or reordered events, stale wallet refresh and a reconnect surge. |
| Supplier path | Contract fixtures for signature validation, replay, status recovery, out-of-order messages, incorrect currency or player binding, reversals, interrupted launches and report mismatches. |
| Regression and operations | Run existing [wallet](../tests/test_wallet_core.py), [idempotency](../tests/test_idempotency_postgres_concurrency.py), [gateway](../tests/test_ws_gateway.py), [outbox](../tests/test_outbox.py), [readiness](../tests/test_readiness.py) and [Mini Roulette](../tests/test_mini_roulette.py) suites plus current frontend and other game regression suites. Test mixed traffic and restore to isolated infrastructure. |

**Release decision.** The current project has the core integration infrastructure. The video establishes the presentation and visible Easy ladder. Approval of a supplier contract or a complete internal rulebook, enforceable eligibility and risk limits, and a clean settlement rehearsal remain prerequisites for real-money operation. This review produced documentation only. Implementation, testing, migration and deployment remain future work.
