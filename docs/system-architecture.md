# SAT / CRICX system architecture

This document describes the SAT working tree at base commit `15ca1d7`, including its existing uncommitted changes. The frontend is branded CRICX, while the API retains several 7E compatibility paths and response shapes. Deployment statements refer to checked-in configuration. The review did not connect to deployed services, inspect private environment values, or run wagering or payment flows.

- [API route reference](architecture-api-reference.md) lists the declared HTTP, SSE, and WebSocket entry points with access rules and handler links.
- [PostgreSQL model reference](architecture-database-reference.md) lists all 76 application tables, their columns and declared foreign keys, and the Alembic head.
- [Findings and recommended work](#findings-and-recommended-work) distinguishes changes to consider from current behavior.

## System overview

SAT is a single backend codebase with separate runtime processes. The Next.js app renders the player and operator interfaces. The main FastAPI app authenticates users, reads domain state, accepts commands, and applies wallet changes through services. Dedicated workers advance live games and perform recovery. PostgreSQL stores identity, financial, and historical records. Redis provides live coordination and fanout. Aviator additionally uses Redis for authoritative in-flight round state and streams operational events into PostgreSQL.

```mermaid
flowchart LR
    Player["Player browser"]
    Operator["Operator browser"]
    Next["Next.js on Vercel<br/>Pages, client services and optional REST rewrites"]
    API["FastAPI on Render<br/>Auth, accounts, cashier, games and admin"]
    Gateway["FastAPI WebSocket gateway<br/>Generic /ws"]
    Lottery["Lottery worker<br/>Periods, settlement and snapshots"]
    Cricket["Cricket worker<br/>Provider refresh and settlement"]
    Aviator["Aviator engine and wallet repair<br/>Round transitions, projection and recovery"]
    Relay["Outbox relay<br/>Event retries and Mini Roulette recovery"]
    Cron["Render scheduled jobs<br/>Road recovery, wallet reconciliation and market report"]
    DB[("PostgreSQL<br/>Users, ledger, orders, bets, history and outbox")]
    Redis[("Redis<br/>Tickets, leases, pub/sub, snapshots and Aviator stream")]
    Firebase["Firebase Phone Auth<br/>SMS and reCAPTCHA"]
    Provider["CricketData / CricAPI"]
    Bank["Bank or UPI rail<br/>Manual transfers"]

    Player --> Next
    Operator --> Next
    Next -->|"REST directly or via rewrite"| API
    Next <-->|"Generic ticketed WebSocket"| Gateway
    Next <-->|"Aviator WebSocket and SSE over API"| API
    Next <-->|"Phone verification"| Firebase
    API -->|"Verify Firebase ID token using Google certificates"| Firebase
    API --> DB
    API <--> Redis
    Gateway -->|"Ticket and account checks"| DB
    Gateway <--> Redis
    Lottery --> DB
    Lottery <--> Redis
    Cricket <-->|"Scores, fixtures and official results"| Provider
    Cricket --> DB
    Cricket --> Redis
    API -->|"Listings and fantasy cache misses"| Provider
    Aviator <--> Redis
    Aviator --> DB
    Relay --> DB
    Relay --> Redis
    Cron --> DB
    Next -.->|"Transfer instructions"| Bank
    Operator -.->|"Verify deposits and send payouts externally"| Bank
```

The diagram shows the configured process split and omits the disabled lottery cron adapter. A typical state change goes from a screen through a domain client to a FastAPI router. The router validates the request and applies authentication, authorization, and appropriate budgets. The domain service locks and writes PostgreSQL records, often posting through the shared wallet ledger. The response returns committed state. A direct event or a flagged outbox event can notify connected browsers, which also resync through REST. [API startup and mounts](../app/main.py), [outbox relay](../app/workers/outbox_relay.py), [WebSocket gateway](../app/ws_main.py).

## Repository and technology stack

| Area | Implementation |
|---|---|
| `frontend/src/app/` | Next.js App Router pages, root layout, shared providers, metadata, and legacy path redirects. |
| `frontend/src/screens/`, `components/`, `context/` | Page features, responsive layout, game controls and visuals, admin UI, and React auth/wallet state. |
| `frontend/src/services/`, `types/`, `utils/` | Fetch client, domain adapters, endpoint resolution, browser clocks, idempotency keys, WebSocket lifecycle, types, and UI utilities. |
| `frontend/public/`, `frontend/src/assets/`, `images/`, `Qr Codes/` | Static art and assets. Browser-served game assets are primarily under frontend public. Cashier code has a local QR asset handler. |
| `app/main.py`, `app/ws_main.py`, `app/api/v1/`, `app/websocket/` | Main ASGI app, generic socket gateway, REST routes and ticketed socket handlers. |
| `app/services/`, `app/core/`, `app/schemas/` | Domain logic, payments, ledger, randomness and game logic, plus security, compliance, observability, and Pydantic contracts. Aviator HTTP/socket adapters and cricket exchange SSE also live in services. |
| `app/models/`, `app/database.py`, `alembic/` | SQLAlchemy models, synchronous psycopg session factory, schema lineage and startup schema checks. |
| `app/workers/`, `app/repositories/`, `app/redis_scripts/` | Scheduler and maintenance entry points, durable outbox enqueue helpers, and atomic Redis transitions for Aviator. |
| `scripts/`, `tests/`, `frontend/test/` | Admin bootstrap and TOTP enrollment, database grants, checks and benchmarks, Python tests and load scenarios, frontend tests and browser smoke scripts. |
| `docs/`, root manifests and `.github/workflows/` | Existing design and operations notes, container and Render configuration, migration workflow, project dependencies and lockfiles. Top-level `services/` is a package marker. |

The frontend manifest declares Next.js 16, React 19, TypeScript, Tailwind CSS 4, native Fetch/WebSocket/EventSource, Firebase Web SDK, Framer Motion and Lucide. Node's test runner with `tsx`, Oxlint and TypeScript provide frontend checks. The backend targets Python 3.11+, FastAPI/Starlette, Uvicorn, Pydantic 2, SQLAlchemy 2, Alembic, psycopg 3, redis-py, HTTPX, PyJWT, cryptography and Sentry. Backend tests use pytest, with dedicated PostgreSQL/Redis integration and load scenarios. [Frontend manifest](../frontend/package.json), [Python manifest](../pyproject.toml), [container](../Dockerfile).

## Frontend and API connections

The root layout renders at request time and wraps screens in `Providers`, `AuthProvider` and `SiteFrame`. Page wrappers delegate to screen components. Path aliases and legacy hash handling normalize navigation. `ProtectedRoute` handles client-side session and admin redirects. The server independently enforces privileged access. `AuthContext` uses a locally cached profile for display and rehydrates from the account API. The client includes cookies and coordinates one refresh at a time per page instance. After a successful refresh, it retries the rejected request once. [Root layout](../frontend/src/app/layout.tsx), [providers](../frontend/src/app/providers.tsx), [auth context](../frontend/src/context/AuthContext.tsx), [API client](../frontend/src/services/api.ts).

| UI module | Backend connection |
|---|---|
| Home and game lobby | Game list and category configuration, static local catalog and images, optional favorite state, public recent wins and SSE. Internal games route to dedicated screens. |
| Signup, login and account | Firebase phone challenge at signup, then account/auth REST. Dashboard and profile use account information, security and settings endpoints. |
| Lottery | REST for snapshots, bets, history, trends and streaks. Generic WebSocket for period, result, personal settlement and balance events. |
| Aviator | REST for ticket, initial/personal state, commands, history and verification. Dedicated Aviator socket on the main API for live rounds, state, commands and timing. |
| Cricket and fantasy | Match feeds, predictions, wagers and per-user history. Generic match events and poll recovery. Current cricket exchange panel uses the house-wager API. Order-book SSE is separate. Cricket fantasy detail requests provider squad, scorecard and points data. |
| Mini Roulette and Road Crossing | REST state, versioned rules and commands, round details and proofs. Road Crossing has optional outbox notifications. Canvas and animation code renders server-returned state. |
| Deposit, withdrawal and history | Cashier and account order APIs for transfers, UTRs, payout destinations, review status and account history. Generic socket updates can refresh wallet and show notices. |
| Admin, VIP and responsible gambling | Operator API and Road Crossing administration, VIP reads and claims, limits and self-exclusion. Activity, affiliate, inventory and mail have their own API contracts. |

REST can go directly to `NEXT_PUBLIC_API_URL` or through Next.js rewrites for `/api/*` and `/bpi/*`. WebSocket URLs are resolved separately. The generic client prefers `NEXT_PUBLIC_WS_URL`, while Aviator resolves the API host. `API_V1_STR` defaults to `/api` for selected routes. Explicit route namespaces also include `/api/v1/*` and legacy paths. Most JSON responses use `status`, `message`, optional `messageCode`, and `data`. Application status 2 signals session expiry and status 8 sends the frontend to the account issue screen on the legacy successful-HTTP path. Health, files, event streams and some errors use their native formats. [Next.js config](../frontend/next.config.mjs), [endpoint resolution](../frontend/src/services/endpointConfig.ts), [response helpers](../app/schemas/common.py), [exception handlers](../app/core/exceptions.py).

## Database and ownership

The shared PostgreSQL server is accessed through a SQLAlchemy session factory with bounded pools, pre-ping and configurable recycling. Request dependencies close sessions and roll back on unhandled errors. Workers open their own sessions. PostgreSQL provides durable ownership, locks and constraints. Model startup checks validate database access, expected tables and the current Alembic head, `57bc91df241a`. A migration-only connection applies schema changes. The diagram shows selected declared relationships. Service-level joins and subsystem tables are described below. [Database bootstrap](../app/database.py), [model registry](../app/models/__init__.py), [full schema reference](architecture-database-reference.md).

```mermaid
erDiagram
    USERS ||--o| WALLETS : owns
    USERS ||--o{ USER_CREDENTIALS : authenticates
    USERS ||--o{ REFRESH_TOKENS : has
    USERS ||--o{ PAYMENT_ORDERS : creates
    PAYMENT_METHODS o|--o{ PAYMENT_ORDERS : funds
    USERS ||--o{ PAYOUT_METHODS : binds
    USERS ||--o{ WITHDRAWAL_ORDERS : requests
    PAYOUT_METHODS ||--o{ WITHDRAWAL_ORDERS : receives
    WITHDRAWAL_ORDERS ||--o{ WITHDRAWAL_LEDGER : records
    WALLETS ||--o{ WALLET_LEDGER : posts
    WALLETS ||--o{ WALLET_HOLDS : reserves
    USERS ||--o{ LOTTERY_BETS : places
    LOTTERY_PERIODS ||--o{ LOTTERY_BETS : settles
    CRICKET_MATCHES ||--o{ CRICKET_BETS : settles
    CRICKET_MARKETS ||--o{ CRICKET_SELECTIONS : defines
    CRICKET_MARKETS ||--o{ CRICKET_EXCHANGE_BETS : accepts
    AVIATOR_ROUND_HISTORY ||--o{ AVIATOR_BET_HISTORY : projects
    USERS ||--o{ ROAD_ROUNDS : plays
    ROAD_RULESETS ||--o{ ROAD_ROUNDS : governs
    ROAD_ROUNDS ||--o{ ROAD_ACTIONS : records
    USERS ||--o{ MINI_ROULETTE_ROUNDS : spins
    MINI_ROULETTE_ROUNDS ||--o{ MINI_ROULETTE_BETS : contains
```

| Domain | Record ownership and links |
|---|---|
| Identity and access | `users.id` is the internal key. `users.user_id` is a public UUID, generated as UUIDv7 for new users. `signup_user_id` is a distinct normalized handle. Mobile and credential identity are unique under their respective constraints. Referral fields connect users to other users. Refresh, revocation, step-up, SMS support and admin-authenticator tables store authentication state. |
| Money | One main wallet per user. The ledger records wallet, user, bucket, amount, before/after balance, entry and business reference. Game holds track reserved currency. Deposit and withdrawal orders have separate lifecycles. A normalized UTR table enforces uniqueness. `wallet_transactions` is the operator transaction feed, and `withdrawal_ledger` tracks withdrawal-specific movements. |
| Catalog and player history | `games`, `game_sessions`, `rounds` and `bets` provide catalog and generic records. Favorites link users and games. The shared bet history actively unions generic bets, lottery bets and fixed-odds cricket bets. Aviator and the cricket house-wager path have dedicated user-history endpoints. |
| Games | Lottery periods are keyed by game and issue, and each wager references a period and user. Aviator retains live money/action and legacy records, plus separate round and bet history projections. Mini Roulette and Road Crossing store versioned round state and outcomes. Road Crossing adds rulesets, per-round actions and operator resolutions. |
| Cricket and fantasy | Fixed-odds bets reference the match and user. The provider fantasy snapshot is per match. House-wager markets, selections, bets and market events form a separate set of tables from peer-order exchange orders, matches, market state and audit logs. Fantasy contests and entries use their own match/contest model. |
| Operations and engagement | Leadership epochs fence scheduled writers. Outbox rows queue events, and idempotency records tie a user and command to a request fingerprint and stored response. Other models cover responsible-gambling limits, self-exclusion, audit logs, attendance, daily claims, gift codes, VIP progress, affiliate commissions, mail and inventory. |

## Authentication, authorization and trust boundaries

1. **Signup.** The browser uses Firebase Phone Auth with invisible reCAPTCHA to verify an E.164 phone number. It sends a Firebase ID token, the phone, signup handle and password to `POST /api/account/register`. The API checks the signed token with Google's cached Firebase certificates, verifies project/issuer, phone provider, time and phone match, and creates the user, Firebase and password credentials, wallet and VIP state in a transaction. Registration returns account identifiers, then the user signs in separately.
2. **Login and refresh.** Phone/password login issues a short-lived access JWT and a rotating refresh JWT as HttpOnly host-only cookies. Defaults are 15 minutes for access and 30 days for refresh with a 30-day absolute session window. The refresh cookie is scoped to `/api/auth/refresh`. Refresh tokens are represented by hashes in PostgreSQL. Rotation tracks the family and revokes it on reuse. Logout clears cookies and revokes the session. Password changes and administrative role/status changes also revoke applicable credentials. New passwords use Argon2id, and existing bcrypt hashes remain verifiable.
3. **Request authorization.** The backend resolves a compatibility `Token` header, Bearer access token or access cookie, validates credential purpose and audience, checks revocation, loads the current account, and applies account status and self-exclusion checks. Individual wallet, game and account commands add their own ownership and eligibility rules. Guest login is implemented with a guest credential. The Google login branch returns an unavailable response. Firebase signup is the active SMS path, and the separate HTTP SMS adapter and challenge models have no mounted send/verify route in this tree.
4. **Privileged writes.** Admin permissions derive from current `ADMIN` or `SUPER_ADMIN` role, active non-guest status, and a matching access-token role. Only Super Admin can change roles or manage another privileged account. Selected actions require the operator's password and a fresh TOTP code in the request. Player withdrawal creation instead consumes a short-lived, single-use password step-up token through `X-Step-Up-Token`. A separate PIN setter stores a hashed PIN, while withdrawal creation uses the step-up token.
5. **HTTP and storage controls.** Cookie-authenticated unsafe methods check Origin against an allowlist. CORS permits credentialed requests from configured origins. Next.js applies a per-request CSP nonce on page requests. FastAPI adds API CSP, frame denial and MIME-sniffing protection. Production adds HSTS and requires secure cookies, a nonlocal PostgreSQL URL configured to require TLS, certificate-verifying `rediss`, a strong app secret, and a separate data-encryption keyring. Bank account numbers use encrypted storage through the payout service. Admin TOTP seeds use encrypted storage. SQL grant scripts separate migration ownership from runtime privileges. Shared Redis request budgets protect selected auth, reward, money and game commands. [Auth routes](../app/api/v1/auth.py), [Firebase verification](../app/services/firebase_phone.py), [credential code](../app/core/security.py), [access checks](../app/core/dependencies.py), [admin MFA](../app/services/admin_mfa.py), [request limits](../app/services/request_limits.py), [production settings](../app/config.py), [frontend CSP](../frontend/src/proxy.ts), [database grants](../scripts/sql/grant_sat_runtime.sql).

## Game logic and settlement

### WinGo, K3 and 5D

| Game | Implemented periods | Result and markets |
|---|---|---|
| **WinGo** | 30 seconds, 1, 3 and 5 minutes | One digit from 0 through 9. Number, size and color wagers. Digits 0 and 5 represent dual-color results with special red/green payouts. Straight number pays 9× net stake, size 2×, and violet 4.5×. |
| **K3** | 1, 3, 5 and 10 minutes | Three dice. Exact total, size, parity, exactly one pair, any triple, or three different dice. Triples lose on size/parity. Exact totals use a configured multiplier schedule by sum. |
| **5D** | 1, 3, 5 and 10 minutes | Five digits A–E. Position number, high/low and parity, plus sum size and parity. Total at most 22 is small. Exact position number pays 9× net stake and the other markets pay 2×. |

Server-side validation includes game, issue, market and stake eligibility. The service locks the period then the wallet, rejects sealed or expired issues, checks the active catalog limit, and debits cash before bonus. It records gross stake, a 2% fee and net stake, and reduces the wager requirement. The per-period random seed is committed before the draw and exposed in settled history. Settlement uses the game's deterministic draw and market rules, changes bet state, posts winnings to cash, and publishes result and balance events. A referred player's placement can create an affiliate commission. TRX WinGo returns a provider-unavailable response. MotoRace is retired for new play, with legacy matching and payout logic retained in source. [Lottery service and rules](../app/services/lottery_service.py), [randomness](../app/services/lottery_rng.py), [lottery models](../app/models/lottery.py).

### Aviator

The worker owns the betting, flight and crash phases. It uses Redis time and Lua transitions for phase changes and coordinates leadership and projection with durable epochs. The player may use two bet slots, place or cancel while eligible, and cash out before the crash. The API derives the multiplier from authoritative time and validates phase, identity and stake. The round commitment and later reveal feed the round-verification endpoint.

In configured `main` wallet mode, PostgreSQL records the money action and wallet movements. Redis tracks live registration and cashout decisions. Registration status, idempotent actions, stream projection and the separate repair worker handle cases where Redis and PostgreSQL complete different parts of a command. Legacy virtual-wallet state and settlement code support older records and the alternate mode. The worker pushes round events over Redis; the API serves player state and both REST and socket commands. [Aviator routes and actions](../app/services/aviator_games.py), [engine](../app/services/aviator_engine.py), [projector](../app/services/aviator_persistence.py), [wallet repair](../app/workers/aviator_wallet_repair.py).

### Cricket and fantasy

- **Provider fixed odds.** The worker fetches fixtures and scores, persists normalized matches, computes quote inputs and applies freshness and state checks. `/api/cricket/bet` supports back and lay on toss and match-winner markets. The server recomputes wager math, including lay liability, validates quoted odds and debits the wallet. Provider results or applicable voids settle pending bets and update the wallet, bet records and clients. The manual sync entry is operator-permission gated. [Cricket routes](../app/api/v1/cricket.py), [feed orchestration](../app/services/cricket_live_mixin.py), [betting and settlement](../app/services/cricket_service.py).
- **House-wager exchange.** `/api/cricket/bets` uses market and selection IDs rather than a generic peer order. It checks quote, price, stake and exposure limits, records liability and supports operator settlement/voiding with audit. The backend gate is `EXCHANGE_BETTING_ENABLED`, off in the Render blueprint. The active panel calls these routes. Peer matching services, database records, book snapshots and SSE exist. The peer-order create/list/cancel HTTP handlers are unwired. [House-wager service](../app/services/cricket_exchange_service.py), [current panel](../frontend/src/components/cricket/CricketExchangePanel.tsx), [order service](../app/services/exchange_order_service.py), [book stream](../app/services/cricket_live_stream.py).
- **Demo and fantasy.** A simulated CSK–MI fixture has its own state and demo bet handler, with no wallet movement. Cricket fantasy data caches provider squad, scorecard and point payloads. The separate fantasy lobby reads local contest data. Joining a contest debits the main wallet, increments capacity and persists the lineup. The free-pass reward has its own flag. [Demo](../app/services/cricket_demo_service.py), [cricket fantasy data](../app/services/cricket_service.py#L667), [fantasy contests](../app/services/fantasy_service.py).

### Mini Roulette, Road Crossing and provider catalog

- **Mini Roulette** has a 12-number wheel and 39 allowed placements. The API issues a local commitment, validates a spin with whole-rupee stakes represented as minor units, creates a wallet hold and settles the numbered result with a signed receipt. Player proof and operator review/refund endpoints are implemented. The outbox worker recovers accepted rounds. Wagering is off in the Render blueprint, and the current RNG runs in the backend process. [Rules](../app/services/mini_roulette_rules.py), [round service](../app/services/mini_roulette_service.py), [RNG and receipts](../app/services/mini_roulette_rng.py).
- **Road Crossing** has free and paid paths. Free play is on in Render and records server-verified lane actions and score without a wallet movement. Paid play requires the feature flag, an approved ruleset and eligible user. Its commitment, versioned play/advance, cashout, return and resolution paths use persisted rounds, wallet holds and signed receipts. Recovery handles expired sessions, and operator controls cover ruleset approval, pause and refund review. Paid play is off in Render. [Routes](../app/api/v1/road_crossing.py), [paid service](../app/services/road_crossing_service.py), [free service](../app/services/road_crossing_free_service.py).
- **Provider catalog.** Startup ensures internal lottery, Aviator, Mini Roulette and Road Crossing catalog entries. External provider launch compatibility routes return HTTP 501. Provider wallet callbacks return HTTP 503. Catalog or historical model coverage does not establish a live provider integration. [Catalog service](../app/services/game_service.py), [provider route handlers](../app/api/v1/games.py).

## Real-time updates and the backend clock

Lottery time is authoritative on the backend. The worker computes UTC issue boundaries aligned to each duration, writes a period for each supported game, settles expired periods, and seals open betting during the closing window. The bet service independently rejects requests when five seconds or less remain. A Redis lease elects the worker leader and PostgreSQL epochs fence protected writes when enabled. The worker ticks at a roughly one-second configured interval and publishes short-lived Redis snapshots. `/current-period` validates the snapshot against the expected issue, falls back to PostgreSQL, and returns 503 with a retry hint when a period is missing. It never creates a round. The Render blueprint selects the worker owner. The cron endpoint is a compatibility response with zero work, even if presented with the selected owner and a valid secret.

```mermaid
sequenceDiagram
    participant W as Lottery worker
    participant P as PostgreSQL
    participant R as Redis
    participant A as Main API
    participant G as Generic gateway
    participant B as Browser
    W->>R: Acquire and renew leader lease
    W->>P: Advance epoch and tick periods
    W->>P: Seal, settle, post payouts and open current periods
    W->>R: Publish snapshot and events
    B->>A: Read current period and history
    A->>R: Read current issue snapshot
    opt Snapshot missing or stale
        A->>P: Read current issue
    end
    A-->>B: Issue, server time, period end and status
    R-->>G: Period, result and personal events
    G-->>B: Notify connected client
    B->>B: Render countdown from server-aligned deadline
    B->>A: Submit wager for specific issue
    A->>P: Lock issue and wallet, validate cutoff, record bet
    A-->>B: Committed command result
```

The lottery UI computes remaining time from `periodEnd` and a clock offset, updating the displayed time locally. It reloads on events, focus and reconnect, with slower recovery polling when connected and backoff plus faster boundary checks when disconnected. Aviator uses its own timestamp and ping/pong clock synchronization. A socket message accelerates reconciliation with server state, while the REST response and stored records remain the basis for money and game history. [Lottery worker](../app/workers/lottery_worker.py), [current-period and cron routes](../app/api/v1/lottery.py), [countdown hook](../frontend/src/components/lottery/useLotteryRound.ts), [Aviator clock sync](../frontend/src/services/aviator_clockSync.mjs).

| Channel | Routing and delivery |
|---|---|
| Generic `/ws` | Main API issues a 60-second audience-scoped ticket. The gateway validates Origin, atomically consumes its Redis nonce, checks active account and revocation, and applies an absolute socket deadline. It uses bounded outbound queues, connection limits and heartbeat/idle checks. Events include `UPD_BALANCE`, lottery results and per-user settlements, cricket updates, notices and VIP updates. |
| Aviator socket | `/ws/aviator` is the browser path on the API host. The alternate `/api/aviator/ws` is also declared. It uses a separate 60-second signed ticket and account checks. The API subscribes to engine events and serves state, acknowledgements, ping/pong and player actions. |
| SSE | `/api/live-wins/stream` polls a shared in-process source and streams recent wins. Cricket exchange SSE sends snapshots and order-book events, with in-process replay/resync and optional Redis fanout. The separate cricket live-score SSE router is unmounted. |
| Direct versus outbox | Pub/sub fans events to connected processes. Selected paths can insert a durable outbox record beside the domain write. The relay claims rows, publishes via Redis and retries failures with backoff. Lottery public results use the outbox when enabled, while personal bet and wallet updates still have direct fanout. Redis pub/sub delivery to each browser is best effort. |

[Generic socket](../app/websocket/endpoint.py), [fanout manager](../app/core/websocket_manager.py), [live wins](../app/api/v1/live_wins.py), [cricket SSE](../app/services/cricket_live_stream.py), [outbox relay](../app/workers/outbox_relay.py).

## Wallet, deposits, withdrawals and transactions

**Wallet accounting.** SQL numeric amounts and service-side decimal arithmetic are used for main wallet mutation. The player total is cash plus bonus. Deposit tracking, vault/gullak, game/withdrawal reserves, wager turnover and lifetime totals are represented separately. `WalletLedgerService` owns balance postings, lock order, reference-based duplicate prevention, freeze/release/settle operations and reconciliation. Its callers include the cashier, admin, games, fantasy and reward services. Command idempotency is also available on selected APIs with a persisted request fingerprint. Some games and order flows have additional dedicated uniqueness and replay rules. [Wallet model](../app/models/wallet.py), [ledger service](../app/services/wallet_ledger_service.py), [command idempotency](../app/services/idempotency_service.py).

**Deposits.** The cashier lists active admin-managed INR UPI/bank methods and instructions. A player creates a pending order with an expiry, pays through their bank or UPI app, then submits the UTR. The backend normalizes and claims the reference, and the order stays pending for a reviewer. Approval credits the tracked deposit amount and active cash, increases deposit totals and turnover, and emits a notice and balance update. Rejection and expiration preserve order history. The stub flag enables test order creation outside production. The signed webhook remains mounted and checks the configured webhook secret and matching stub order without consulting the order-creation flag. [Cashier API](../app/api/v1/cashier.py), [wallet order service](../app/services/wallet_service.py), [admin UTR review](../app/services/admin_service.py#L410).

**Withdrawals.** A user binds an owned UPI or bank method, confirms their password for step-up, and submits a request. The API checks amount, daily usage, payout destination, eligible cash plus bonus and remaining turnover. It debits eligible buckets and reserves the amount in `frozen_withdrawal`, creating an `IN_REVIEW` order. Pending requests can be expedited or cancelled. The operator approves, rejects, marks processing or records the payment as paid. Rejection, cancellation or failure restores the reserved buckets. Payment clears the reserve and updates lifetime totals. The actual bank/UPI payout is an external operator action. Player order views and admin transaction/withdrawal screens read their respective records. [Withdrawal service](../app/services/wallet_service.py#L420), [operator transitions](../app/services/admin_service.py#L515), [order history](../app/api/v1/bets.py).

## Admin panel and supporting modules

`/admin` uses the same frontend and API deployment as the player interface. The operator UI calls stats and market analysis, user list/detail and role/status actions, payment-method management, deposits/UTR review, withdrawals and wallet adjustments. Sensitive actions record the actor and reason. Role mutations revoke refresh sessions and protect the last active Super Admin. Road Crossing has a dedicated admin section and rule/resolution workflow. Mini Roulette also has operator review/refund APIs. Initial operator creation and TOTP enrollment use repository scripts. [Admin screen](../frontend/src/screens/AdminPage.tsx), [admin API](../app/api/v1/admin.py), [admin service](../app/services/admin_service.py), [Road Crossing admin panel](../frontend/src/screens/RoadCrossingAdminPanel.tsx), [operator scripts](../scripts/README.md).

| Module | Current behavior |
|---|---|
| VIP and rewards | VIP configuration and progress, reward claims, attendance, gift codes and affiliate claims use persisted records and wallet postings where applicable. The wheel and fantasy free pass are feature-gated. Money-pot and festival compatibility handlers include hard-coded responses. Festival claim responses do not post money. |
| Account and notifications | Profile updates, favorites, mail read/unread, bag items and some claims are implemented. Generic socket notices surface in the global UI. The `/api/push/*` and PWA telemetry handlers acknowledge requests without persisted subscriptions, delivery, or an analytics sink in those handlers. |
| Responsible gambling | UI consent banner, age and jurisdiction checks, stored limits, and temporary or permanent self-exclusion. The current eligibility and enforcement gaps are listed below. |
| Operations | Market analysis reads wager data for reporting. Reconciliation checks financial consistency with persisted progress. Worker heartbeats, Prometheus-format metrics, structured logs and optional Sentry telemetry report selected operational state. |

[VIP](../app/api/v1/vip.py), [activity](../app/services/activity_service.py), [affiliate](../app/services/promotion_service.py), [mail and inventory](../app/api/v1/mail.py), [festival responses](../app/api/v1/festivals.py), [telemetry](../app/api/v1/telemetry.py), [responsible gambling](../app/api/v1/compliance.py), [maintenance](../app/workers/maintenance.py).

## Third-party integrations and deployment

| Integration | Use and configuration boundary |
|---|---|
| Firebase and Google | Browser Phone Auth, invisible reCAPTCHA, SMS and ID-token issuance. The backend fetches Google public certificates and validates against its Firebase project. The four frontend Firebase settings and backend `FIREBASE_PROJECT_ID` must refer to the same project. The current tree does not use the removed Turnstile widget. |
| CricketData / CricAPI | Fixture discovery, live scoring, match details and provider result settlement. Squad, scorecard and points also feed the fantasy detail cache. Provider request budgets, low-quota mode, refresh intervals and stale-market guards are configurable. |
| Bank / UPI | Manual INR deposit instructions and UTR verification, plus manual payout review. There is no live payment gateway or payout API adapter. The stub webhook solely exercises a nonproduction integration path. |
| Sentry | Optional backend/worker error capture with PII disabled and scrub hooks. No checked-in frontend Sentry client configuration. |
| Vercel, Render, GitHub Actions | Vercel hosts the Next.js frontend. Render declares Docker services and cron jobs. The GitHub workflow is manually dispatched to migrate and apply runtime grants before releasing dependent services. |

[Firebase client](../frontend/auth.js), [cricket provider](../app/services/cricket_feed.py), [payment provider abstraction](../app/services/payment_providers.py), [observability](../app/core/observability.py), [Vercel configuration](../frontend/vercel.json), [Render blueprint](../render.yaml), [migration workflow](../.github/workflows/render-migrate.yml).

### Render topology and release

| Process | Configured instances or schedule | Responsibility |
|---|---|---|
| `sat-api` | 2 web instances | `app.main:app`, REST, SSE and Aviator socket, plus generic compatibility socket. |
| `sat-ws-gateway` | 2 web instances | `app.ws_main:app`, generic socket, gateway health and metrics. |
| `sat-lottery-worker` | 2 workers | One elected scheduler tick leader, with hot standby. |
| `sat-cricket-worker` | 1 worker | Data sync under PostgreSQL advisory leadership. |
| `sat-aviator-engine` | 1 worker | Worker-mode round engine and stream projection. |
| `sat-aviator-wallet-repair` | 2 workers | Repair batches with row locking and skip-locked work selection. |
| `sat-outbox-relay` | 1 worker | Publish queued events and recover Mini Roulette rounds. |
| `sat-lottery-tick-cron` | Every minute, flag off | Compatibility HTTP tick caller. Vercel has an empty cron list. |
| `sat-road-crossing-recovery` | Every minute | Recover expired Road Crossing rounds. |
| `sat-wallet-reconciliation` and `sat-market-report` | Daily at 02:00 and 02:30 respectively, per cron expressions | Reconcile wallets and produce a rolling 24-hour market report. |

The blueprint declares Singapore and disables automatic deploy triggers. Backend services use a Python 3.11 slim image, frozen uv dependencies, and a non-root runtime user. `/health` is the Render health check. `/ready` and `/readyz` additionally check PostgreSQL schema/Alembic head, Redis and configured worker heartbeats. Metrics routes require a monitoring token in production. The migration workflow uses `MIGRATION_DATABASE_URL` to run `alembic upgrade head` and apply the runtime grant allowlist. Runtime processes use `DATABASE_URL`. Neither the external database nor the Redis service is provisioned by the blueprint. The local Aviator Compose file provisions PostgreSQL and Redis with migration, two API instances, and the engine for local exercises. [Render services](../render.yaml), [Dockerfile](../Dockerfile), [readiness](../app/core/readiness.py), [monitoring](../app/core/monitoring.py), [local Compose](../docker-compose.aviator.yml).

### Environment configuration

| Area | Variables and checked-in behavior |
|---|---|
| Browser endpoints | `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_API_PROXY_ORIGIN`, `NEXT_PUBLIC_WS_URL`, `NEXT_PUBLIC_SITE_URL`. Only public values belong in browser configuration. Next config has legacy fallbacks for `VITE_API_URL` and `VITE_WS_URL`. |
| Signup | `NEXT_PUBLIC_FIREBASE_API_KEY`, `NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN`, `NEXT_PUBLIC_FIREBASE_PROJECT_ID`, `NEXT_PUBLIC_FIREBASE_APP_ID` and backend `FIREBASE_PROJECT_ID`. |
| Data and identity | `ENVIRONMENT`, `DATABASE_URL`, `MIGRATION_DATABASE_URL`, `MIGRATION_MODE`, `REDIS_URL`, `SECRET_KEY`, `DATA_ENCRYPTION_KEYS`, `DATA_ENCRYPTION_ACTIVE_KEY_ID`, legacy `WITHDRAWAL_ENCRYPTION_KEY`, and DB pool settings. |
| Origins and sessions | `BACKEND_CORS_ORIGINS`, `WS_ALLOWED_ORIGINS`, `AUTH_COOKIE_SECURE`, `AUTH_COOKIE_SAMESITE`, access/refresh/absolute/step-up lifetime variables, and socket connection, size and queue limits. Render uses secure cookies, `SameSite=None`, and enables API socket aliases. |
| Workers and delivery | `LOTTERY_TICK_OWNER`, `LOTTERY_WORKER_INTERVAL_SECONDS`, `LOTTERY_RENDER_CRON_ENABLED`, `LOTTERY_CRON_SECRET`, `LOTTERY_TICK_API_URL`, `READINESS_REQUIRED_WORKERS`, `OUTBOX_*`, `EPOCH_ENFORCEMENT_ENABLED`, `IDEMPOTENCY_ENABLED` and retention, plus wallet and market-report owners. Render selects the lottery worker, enables global API idempotency and lottery-result outbox, and runs the paid Road Crossing recovery schedule with paid wagering off. |
| Cricket | `CRICKET_API_KEY` or its `CRICKETDATA_API_KEY` settings alias, provider sync/quota settings, `CRICKET_SSE_REDIS_ENABLED`, `EXCHANGE_BETTING_ENABLED`, and odds/exposure/quote settings. Render enables cricket SSE Redis fanout and disables house-exchange betting. |
| Other game and payments | `AVIATOR_ENGINE_MODE` and `AVIATOR_WALLET_MODE` are `worker` and `main` in Render. Aviator has timing, growth, house-edge and stake settings. `ROAD_CROSSING_FREE_PLAY_ENABLED` is on. `ROAD_CROSSING_WAGERING_ENABLED` and `MINI_ROULETTE_WAGERING_ENABLED` are off. `PAYMENT_STUB_ENABLED` is off in production. Its test webhook uses `PAYMENT_WEBHOOK_SECRET`. |
| Observability and local use | `MONITORING_TOKEN`, optional `SENTRY_DSN` and `SENTRY_RELEASE`, and nonproduction switches including `TESTING`, `DB_ECHO`, and `ENABLE_BACKGROUND_CLOCK`. The background clock hook is development-only and used for cricket sync. |

[Backend settings](../app/config.py), [backend environment example](../.env.example), [frontend environment example](../frontend/.env.example), [Render overrides](../render.yaml).

## Findings and recommended work

Priorities below describe impact inferred from the source. They do not indicate a production incident or a live deployment check.

| Priority | Observed implementation | Recommended work |
|---|---|---|
| High | A setting called the daily deposit limit compares each new amount against the threshold individually. The weekly/monthly deposit, daily loss and session-time fields are persisted without equivalent checks in the examined financial and game paths. [Compliance guard](../app/core/compliance_guard.py), [limits route](../app/api/v1/compliance.py). | Enforce cumulative limits under the same transactions that admit the deposit or wager. Cover concurrent commands, reversals, day boundaries and reset behavior. |
| High | Signup takes a user-supplied age with a default. Users default to `age_verified=True`, and jurisdiction checks may accept a missing state. Eligibility checks vary by feature. The UI consent banner is local storage. [Signup schema](../app/schemas/auth.py), [user model](../app/models/user.py), [compliance guard](../app/core/compliance_guard.py). | Define verified age, location and account eligibility requirements for real-money activity, then apply a server-enforced policy consistently across deposits and wagers. |
| High | Self-exclusion sets the account to `RESTRICTED`, including for temporary exclusions. The common user dependency rejects that status before evaluating the exclusion end time. No automatic restoration path was found. [Self-exclusion route](../app/api/v1/compliance.py#L58), [current-user check](../app/core/dependencies.py#L37). | Model temporary exclusion separately from operator restriction, define restoration behavior, and preserve exclusion protections on every money path. |
| High | UTR review and payout completion depend on operator action outside the app. Withdrawal detail returns full destination and account data under `payments.read`. Payment-method writes use role permission and a budget but do not request the extra password/TOTP check used for deposit approval and wallet adjustments. [Admin routes](../app/api/v1/admin.py), [withdrawal detail](../app/services/admin_service.py#L670). | Reconcile treasury records to bank/provider records, require independent approval for high-impact financial changes, and mask or step up access to full payout details. |
| High | The generic socket consumes its ticket nonce at connect, while Aviator validates a signed ticket and checks its identifier without one-time consumption. Generic accepted sessions check expiry and idle time, without periodic account or revocation checks in that loop. Aviator uses separate connect/message handling and does not enter the generic connection admission path. [Generic socket](../app/websocket/endpoint.py), [Aviator socket](../app/services/aviator_games.py#L1762). | Unify socket admission and connection budgets, bind short-lived tickets to one use, and close active streams promptly when account eligibility or session status changes. |
| Medium | The shared runtime grant allowlist separates schema ownership from runtime access, with row ownership enforced principally by application queries. The repository's PostgreSQL row-level security document describes a future design. [SQL grants](../scripts/sql/grant_sat_runtime.sql), [RLS design](security/row-level-security-design.md). | Pilot narrower service roles and targeted row-level controls on high-value player-owned data. Test player, admin and worker access against PostgreSQL. |
| Medium | The stub payment webhook stays mounted with order creation disabled. If a webhook secret and a matching pending stub order are present, the handler can still record a settlement. [Stub webhook](../app/api/v1/cashier.py#L40), [gateway settlement](../app/services/wallet_service.py#L311). | Gate both sides of the test provider and isolate stub orders from shared deployment data. |
| Medium | Mini Roulette and Road Crossing use the versioned data keyring for seed encryption, but derive receipt-signing keys from the app secret. Proof verification and session-key rotation share a lifecycle dependency. [Data keyring](../app/services/data_encryption.py), [Mini Roulette receipts](../app/services/mini_roulette_rng.py), [Road Crossing receipts](../app/services/road_crossing_rng.py). | Version and rotate game-signing keys independently. Retain former verification keys so previously issued receipts can still be checked. |
| Medium | Signup fixes password length to eight characters. Refresh synchronization is per JS process, while reuse handling can revoke the whole family. Multiple tabs can issue independent refreshes. [Signup schema](../app/schemas/auth.py), [frontend refresh](../frontend/src/services/api.ts), [token rotation](../app/services/auth_service.py#L62). | Permit longer signup passwords and test multi-tab refresh coordination and revoked-family behavior. Keep rotation and replay detection in place. |
| Medium | Render routes liveness through `/health`. Lottery standby can publish a heartbeat while its scheduler is inactive, and the cron compatibility endpoint cannot advance rounds. Direct pub/sub delivery can miss events during reconnect. [Render blueprint](../render.yaml), [lottery worker](../app/workers/lottery_worker.py#L62), [cron handler](../app/api/v1/lottery.py#L31). | Alert on current-period age, scheduler ownership, outbox backlog, Aviator projection lag and wallet drift. Verify Redis persistence, failover and recovery with a release rehearsal. |
| Medium | Peer exchange order lifecycle routes and the separate live-score SSE mount are missing. The house-wager exchange is gated off in the blueprint. Shared player history joins only generic, lottery and fixed-odds cricket sources, so the independent game/history views remain important. [Cricket client](../frontend/src/services/cricketService.ts), [API mount table](../app/main.py), [bet history](../app/services/bet_history_service.py). | Align active frontend clients to the supported wager contracts and label or remove inaccessible paths. Define one player-history contract or link game-specific histories explicitly. |
| Medium | Fantasy contest entry persists a lineup and fee, with no contest scoring, ranking and prize settlement worker found. PWA push acknowledgement, festival rewards and some provider routes are compatibility responses. TRX has no chain result integration. The environment example still lists unused remote roulette RNG variables, while current roulette receipts are local. [Fantasy service](../app/services/fantasy_service.py), [telemetry](../app/api/v1/telemetry.py), [lottery engine](../app/services/lottery_service.py), [roulette RNG](../app/services/mini_roulette_rng.py), [env example](../.env.example). | Keep unsupported features unavailable until their end-to-end contracts exist. Align frontend copy, environment examples and operator runbooks with the implemented behavior. |
