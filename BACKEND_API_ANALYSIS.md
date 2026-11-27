# Public backend and API observations: BDG GAME

**Target:** [bdgin9.com](https://bdgin9.com/#/)  
**Reviewed:** 2026-11-23  
**Method:** Guest browser inspection, rendered DOM, and resource references present in the page. No authenticated session, credential submission, payment, or game wager was used.

> This report describes the reference site only. The FastAPI/SQLAlchemy services in this workspace are a separate local implementation and are not evidence of bdgin9.com's backend.

## Findings and confidence

### Confirmed

- The live document references a first-party JavaScript application bundle (`/assets/js/index-DHUsDm61.js`) and a first-party configuration resource (`/web/config?_key=ar055`). Referencing a script does not by itself establish that every request succeeded or reveal its response schema.
- It also references Google Tag Manager's `gtag.js` with measurement ID `G-5EN9KNG702` and a Cloudflare Insights beacon script. This confirms client-side references, not the exact analytics events or data transmitted.
- Homepage imagery references `ossimg.bdginht.com/IndiaBDG/...`, an image host separate from the app origin. The observed rendered capture includes a logo and category/banner assets on this host.
- The guest login UI exposes phone-number and email/account modes, country calling code, password, remember-password, forgot-password, login, and register controls. The public promotion page requires login to view a personal invitation code and team/commission details.
- The browser-visible routes include `/#/`, `/#/promotion`, and `/#/login?redirect=/`. The app uses hash-style client routing in these observed states.
- Public promotion copy describes referral attribution, subordinate levels, commission calculation, and wallet credit. This is business copy, not a verified API/database transaction.

### Unknown (not captured or not publicly exposed)

- REST endpoint inventory, request methods/bodies, response schemas, status codes, backend hostnames, API versioning, GraphQL endpoints, and error behavior.
- Actual network request/response log for XHR/fetch, WebSocket or Server-Sent Events connections, polling intervals, and real-time message formats. The page inspection surface did not provide a reliable network log; no websocket endpoint was observed in the available public evidence.
- Login/register protocol, OTP delivery, password handling, token/cookie names and lifetime, refresh flow, CSRF controls, device binding, session revocation, and storage location. These require network/authenticated evidence.
- User, game, wallet, bet, transaction, referral, promotion, and notification data schemas; database engine, tables, indexes, consistency model, and retention rules.
- Payment processors, UPI/bank integrations, casino aggregators, game provider callbacks, blockchain nodes, and admin/back-office services. UI references to UPI, withdrawals, TRX, games, or promotions do not establish an integration.
- Server-side result generation, randomness certification, settlement logic, and ledger reconciliation.

## Frontend-to-backend interaction map

| Public feature | Observable client-side signal | Backend communication status |
| --- | --- | --- |
| Homepage shell and game catalog | App bundle, configuration resource, category/game labels, banners | **Unknown** which content is static, configuration-driven, or fetched after load. |
| Winning information / earnings chart | Masked names and amounts displayed in guest UI | **Unknown** data endpoint, freshness, and provenance. Do not treat displayed totals as audited records. |
| Account balance and refresh/message icons | Balance-like amount and controls in guest capture | **Unknown** whether live API requests occur or which data is authenticated. |
| Login and registration | Form controls and login route | **Unknown** endpoint and authentication/session protocol; forms were not submitted. |
| Promotion center | Public explanatory copy; private fields gated by login | **Unknown** API and commission records; only page copy is public. |
| Lottery game tiles | Names and categories in the lobby | **Unknown** game launch and result communications; no game round was entered. |
| Customer Service | Header control | **Unknown** target and provider; not opened. |
| Static media/configuration | First-party script/config references; separate image host | Resource references confirmed; content formats and update mechanisms unknown. |
| Analytics | GTM and Cloudflare Insights scripts referenced | Script inclusion confirmed; event names, consent behavior, and transmitted fields unknown. |

## API, GraphQL, sockets, sessions

- **REST — Unknown:** The visible config URL uses a web path, but the inspection did not establish a REST contract. Do not infer paths from this URL.
- **GraphQL — Unknown:** No GraphQL route or payload was exposed by the inspected UI. Absence from this narrow evidence is not proof the service does not exist.
- **WebSocket/SSE — Unknown:** No connection was confirmed. Claims about socket gateways, Redis pub/sub, push topics, or countdown broadcasts are unsupported by this observation.
- **Authentication/session — Unknown beyond form affordances:** The form implies account authentication, but token/cookie/session mechanics were not inspected. No authorization state or browser storage claims are made.
- **Data/database — Unknown:** A client-facing app cannot establish the backend database model. No database endpoint, schema, or database traffic was publicly exposed.

## Third-party services

| Service signal | Status | What can be concluded |
| --- | --- | --- |
| `ossimg.bdginht.com` media URLs | Confirmed | Images are referenced from a separate host; cloud/vendor ownership and storage configuration are not verified here. |
| Google Tag Manager `gtag.js` | Confirmed reference | Analytics library is included; data collection specifics unknown. |
| Cloudflare Insights beacon | Confirmed reference | Beacon script is included; CDN/WAF topology or site proxying is not thereby proven. |
| UPI/bank payment, casino providers, TRON | Unknown | Ticker copy, category labels, or marketing claims are not evidence of a functioning integration. |

## Evidence boundary

The reference site was inspected as a logged-out visitor. Dynamic application bundles may contain further client logic, but the available inspection did not establish their network contracts. This document intentionally avoids publishing guessed endpoint names, database schemas, cryptographic claims, or speculative backend vendors. The local repository's routes and models must be documented separately and must not be attributed to bdgin9.com.
