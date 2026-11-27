# BDG GAME: complete public system architecture assessment

**Target:** [bdgin9.com](https://bdgin9.com/#/)  
**Reviewed:** 2026-11-23  
**Scope:** Public, logged-out website behavior and resources visible in the rendered app. This is not a penetration test, account audit, or description of the separate application implemented in this workspace.

## Confidence key

- **Confirmed** — directly seen in public UI or referenced by the current page.
- **Likely** — consistent with the available evidence, but not directly established.
- **Unknown** — no adequate public evidence. No specific architecture is asserted.

## Executive summary

**Confirmed:** bdgin9.com serves a mobile-oriented, hash-routed web app branded **BDG Game**. The guest homepage provides a category lobby, lottery catalog, promotions, a login entry, public referral-program copy, and visible winning/earnings feeds. The page references a first-party JS bundle and configuration resource, image assets on `ossimg.bdginht.com`, Google Tag Manager, and a Cloudflare Insights beacon.

**Likely:** The interface is a client-rendered SPA with data and/or configuration loaded at runtime. The hashed JavaScript assets and in-place category selection support this interpretation; exact frontend libraries and deployment pipeline were not established from the live evidence.

**Unknown:** Backend language/framework, REST or GraphQL contract, live sockets, authentication/session internals, database, game engine/provider, payment processing, transaction ledger, random-result mechanism, and admin tools. The guest UI cannot substantiate these details.

## 1. Public features and routes

| Feature area | Status and public evidence |
| --- | --- |
| Homepage | **Confirmed:** Header, notices, balance-like strip, categories, catalog, winning information, earnings chart, install affordance, and bottom navigation. |
| Login / registration | **Confirmed:** Login route and form affordances for phone or email/account, country code, password, remember password, forgot password, login, and register. Registration requirements and auth protocol **Unknown**. |
| User dashboard / profile | **Unknown:** Account entry is present; authenticated dashboard and personal profile were not accessed. |
| Games | **Confirmed:** Lottery has 16 named tiles over five subcategories; other top-level categories are visible. Rules, individual non-lottery catalog, result screens, and provider connections **Unknown**. |
| Wallet / transactions | **Confirmed:** Guest homepage shows a masked member label, a rupee balance-like value, and refresh/message icons in the captured rendering; banner mentions UPI and withdrawal guidance. **Unknown:** whether the value is live, wallet schema, payment providers, settlement, and transaction history. |
| Promotions / rewards | **Confirmed:** Public agency promotion page describes a six-level referral structure and commission copy. Activity page exposes invite wheel, gifts/redemption code, attendance bonus, and event-reward login gate. Actual reward fulfillment **Unknown**. |
| Notifications | **Confirmed:** Homepage message/bell icon and announcement detail control. **Unknown:** inbox, push channel, message persistence, and APIs. |
| Customer support | **Confirmed:** Header control and password-help copy. Support destination/provider **Unknown**. |
| Settings | **Unknown:** Language selector is visible, but account settings and persistence behavior were not inspected. |
| Admin functionality | **Unknown:** No public admin interface or documentation was observed. |

Observed routes: `/#/`, `/#/promotion`, and `/#/login?redirect=/`. No additional routes were guessed.

## 2. Frontend architecture

- **Confirmed:** Browser routes use the URL hash in observed states. Category selection updates visible content without changing the homepage hash.
- **Confirmed:** The document references hashed JS assets such as `/assets/js/index-DHUsDm61.js`, a configuration resource at `/web/config?_key=ar055`, and asset URLs on a separate image host. These filenames indicate a bundled client app but do not by themselves identify the framework.
- **Likely:** Client-rendered SPA; mobile-first layout; runtime config and catalog state may be split between bundled and fetched data.
- **Unknown:** Vue/React version, router/state libraries, service-worker behavior, PWA manifest/install semantics, client cache strategy, API client, source maps, and exact build tool.

### Public navigation map

```mermaid
flowchart TD
  H[Guest homepage /#/]
  H --> L[Lottery catalog]
  L --> W[Win Go tiles]
  L --> D[5D tiles]
  L --> K[K3 tiles]
  L --> T[Trx Win tiles]
  L --> M[MotoRace tile]
  H --> C[Other categories: Original, Slots, Sports, Popular, Casino, Rummy, Fishing]
  H --> A[Activity and rewards]
  H --> P[Promotion /#/promotion]
  H --> I[Login /#/login?redirect=/]
  P -->|personal invite/team data gated| I
  A -->|event rewards gated| I
  H --> S[Customer Service control]
```

## 3. Observable system boundary and communications

### Confirmed resource references

1. The homepage references its first-party application JS and `/web/config?_key=ar055`.
2. Image URLs use `ossimg.bdginht.com/IndiaBDG/...`.
3. The page references Google Tag Manager's `gtag.js` (`G-5EN9KNG702`) and a Cloudflare Insights beacon.

These are client resource references. They do **not** establish a REST API, GraphQL schema, the response bodies, CDN topology, or which user data is transmitted.

### Frontend feature communication status

| Frontend surface | How it may communicate | Evidence status |
| --- | --- | --- |
| App/config/bootstrap | First-party bundle and config URL are referenced | **Confirmed references;** response contract and bootstrap sequence **Unknown**. |
| Lobby, catalog, winning feed, earnings | Could be bundled, configured, or fetched | **Unknown** which path is used or whether values are live. |
| Login and account state | Login form is visible | Authentication endpoints, cookies/tokens, session storage and refresh **Unknown**. |
| Wallet, deposit, withdrawal, records | UI hints and copy are visible | API, payment integration, ledger, and transaction lifecycle **Unknown**. |
| Games/results/history | Game tiles are visible | Round API, polling/socket channel, result payload and history service **Unknown**. |
| Promotions/referrals | Public copy and gated area are visible | Referral/commission endpoints, calculations, and wallet credit operations **Unknown**. |
| Support/notifications | Buttons/icons are visible | Transport, provider, and endpoints **Unknown**. |
| Analytics | GTM and Cloudflare beacon scripts referenced | Event flow and payload **Unknown**. |

No REST/GraphQL requests, WebSocket/SSE connection, or backend response payload was confirmed in the available guest inspection. Lack of evidence is not proof that those mechanisms do not exist.

## 4. Authentication and user sessions

- **Confirmed:** Login UI supports phone-number and email/account modes, an initial India calling code, password, remember-password affordance, and forgot-password link. The login route preserves a `redirect=/` query value.
- **Unknown:** Registration fields and verification; password hashing/transport; OTP; access/refresh token format; session cookies; local/session storage; device/session management; authorization scopes; CSRF; MFA; logout/revocation; KYC.
- No login credentials, OTP, or personal data were supplied. Consequently, no authenticated-only behavior is asserted.

## 5. Data and database architecture

- **Confirmed:** Public UI renders game labels, promotion text, masked names, and currency-formatted amounts.
- **Unknown:** Entity schema, database technology, transaction isolation, ledger journal, IDs, indexes, retention, audit records, encryption, cache, message queue, and admin data model.
- No database-related operation or database endpoint was publicly exposed. A client display is not sufficient to infer data types or storage design.

## 6. Game functionality

The guest-visible lottery catalog contains **Win Go 30s / 1Min / 3Min / 5Min; 5D 1Min / 3Min / 5Min / 10Min; K3 1Min / 3Min / 5Min / 10Min; Trx Win Go 1Min / 3Min / 5Min / 10Min; MotoRace 1Min**. The visible non-lottery headings are **Original, Slots, Sports, Popular, Casino, Rummy, Fishing**. Popular tiles show percentages labelled RTP.

**Unknown:** How a round starts, rules, wager controls, result presentation, histories, game-specific request flows, external providers, RNG/seed generation, payout/settlement, and meaning or audit basis of displayed RTP. Marketing labels and visible winnings are not proof of game mechanics or fairness. The per-title table is in `GAME_FUNCTIONALITY.md`.

## 7. Wallet and transaction flows

- **Confirmed:** Homepage copy advises users about UPI recharge IDs and about bank-card details and withdrawal timing. Public display includes a rupee balance-like amount. Promotion copy says referral commission is credited to a wallet.
- **Unknown:** Cashier screens and requirements; payment provider; UPI intent/QR flow; bank/card handling; payout status transitions; fees; callbacks; reconciliation; wallet holds; bet debits/credits; transaction identifiers; transaction history APIs; regulatory checks.
- No deposit, withdrawal, or wager was initiated. No end-to-end money flow can be confirmed from copy alone.

### Public copy versus verifiable flow

```mermaid
sequenceDiagram
  participant V as Visitor
  participant UI as BDG public UI
  participant BE as Backend (implementation unknown)
  V->>UI: Open promotion page
  UI-->>V: Public referral and commission terms
  V->>UI: Request invite/team details
  UI-->>V: Login gate
  Note over UI,BE: Authenticated API, commission calculation, and wallet credit were not observed
  Note over V,BE: No registration, deposit, wager, or withdrawal was performed
```

## 8. Third-party services and admin

- **Confirmed resource references:** Separate image host `ossimg.bdginht.com`, Google Tag Manager script, Cloudflare Insights beacon script.
- **Unknown:** Vendor contract/ownership of image hosting, CDN/WAF proxying, payment service provider, casino aggregator, sports feed, customer support provider, blockchain service, identity verification, and analytics event payloads.
- **Unknown:** Admin/back-office existence, routes, roles, permissions, risk controls, game configuration, support console, and operator APIs. None were publicly documented by the inspected pages.

## 9. System-level architecture diagram

Solid edges show page elements or referenced resources. Dashed edges denote plausible runtime communication that was not confirmed.

```mermaid
flowchart LR
  U[Guest browser]
  SPA[BDG Game mobile web app<br/>hash routes observed]
  CFG[First-party config resource<br/>/web/config?_key=ar055]
  JS[First-party hashed JS bundle]
  IMG[Image host<br/>ossimg.bdginht.com]
  GTM[Google Tag Manager script]
  CF[Cloudflare Insights beacon script]
  API[Application APIs<br/>unknown]
  AUTH[Authentication/session service<br/>unknown]
  GAME[Game and result services<br/>unknown]
  WALLET[Wallet/payment/ledger services<br/>unknown]
  DB[(Database<br/>unknown)]
  ADMIN[Admin/back office<br/>unknown]

  U --> SPA
  SPA --> JS
  SPA --> CFG
  SPA --> IMG
  SPA --> GTM
  SPA --> CF
  SPA -. unverified .-> API
  API -. unverified .-> AUTH
  API -. unverified .-> GAME
  API -. unverified .-> WALLET
  API -. unverified .-> DB
  ADMIN -. unverified .-> API
```

## 10. Evidence limitations and separation from this workspace

The browser view was unauthenticated. It established public screens and resource references only. It did not provide network logs or inspect backend responses. Therefore detailed contracts, framework/vendor choices, cryptographic outcome claims, database tables, and financial lifecycle claims remain **Unknown**.

This workspace contains its own FastAPI/SQLAlchemy backend and local game/payment models. Those are a separate REA implementation and are deliberately excluded as evidence of the reference site. For the concrete local app architecture, inspect its source independently; do not transfer its routes or schemas to bdgin9.com.
