# Security Audit

See the [Phase 5 verification report](docs/security/phase-5-review.md) for current findings and test results. The material below records the original audit.

**Scope:** Current working tree in this repository. This review is static and local; it did not contact production or third-party services. The working tree was already modified before the audit began, so findings describe the files as they stood during review and may not match `HEAD`.

## Executive summary

**Overall risk: High.** The SMS login flow grants a full session using a fixed one-time code that is independent of phone ownership. An unauthenticated caller can request a challenge for a target number and then authenticate without receiving a message. This is an account-takeover path. Other important issues are legacy WebSocket routes that accept access JWTs in URLs, an uncapped public SSE endpoint that polls the database per client, and plaintext request logs copied into Docker images.

There are useful controls already present: password hashes use bcrypt, access and refresh credentials have distinct JWT purposes and audiences, refresh tokens rotate, sensitive withdrawal actions use single-use step-up tokens, wallet changes use a ledger, admin routes check the current database role, production requires secure cookies and exact HTTPS CORS origins, and the Docker image runs as a non-root user. These controls do not offset the SMS bypass.

No confirmed SQL/NoSQL injection, XSS sink, user-controlled SSRF, command injection, unsafe deserialization, or file-upload path was found in the reviewed application paths. LLM/RAG features are not present. Python dependency CVEs could not be checked with a local advisory scanner; the Python build also does not consume the checked-in lockfile.

## Phase 1: architecture and data flows

- **Stack:** FastAPI/Python 3.11, Pydantic, SQLAlchemy, Alembic, PostgreSQL, Redis, and a Next.js/React TypeScript frontend. The Python app is split into REST/API routers, websocket and SSE handlers, domain services, and separate game/settlement workers.
- **Entrypoints:** `app.main:app` serves the REST API and compatibility WebSockets; `app.ws_main:app` serves the dedicated WebSocket gateway; worker modules handle Aviator, cricket, lottery, wallet repair, and outbox work. Render configuration defines these services. Vercel configuration defines the Next.js frontend.
- **Main flows:** Browser authentication calls account endpoints; the backend verifies credentials, stores refresh-token hashes, and issues access/refresh cookies. The browser then calls authenticated wallet, betting, and account routes and obtains short-lived WebSocket tickets. Betting and cashier operations update PostgreSQL wallet/ledger records; Redis coordinates realtime game state and event fanout. Workers settle games and reconcile projections. Cricket data comes from a configured external provider; payment callbacks use signed raw-body webhooks or manual UTR review.
- **Trust boundaries:** Browser to frontend/API; browser to WebSocket gateway; API and workers to PostgreSQL/Redis; backend to cricket, captcha, and payment providers; deployment configuration to the managed Render/Vercel environments.
- **Sensitive data:** Password hashes, access/refresh credentials, OTP challenges, phone/email/profile data, wallet balances and ledger history, UTR/deposit/withdrawal details, bank payout destinations, game wagers/outcomes, provider credentials, and encryption/signing keys.

## Findings

| ID | Severity | Type | Location | Status |
|---|---|---|---|---|
| AUD-01 | High | Authentication / account takeover | `app/services/auth_service.py:447-464`; `app/api/v1/auth.py:111-126` | Confirmed |
| AUD-02 | Medium | WebSocket credential exposure | `app/websocket/endpoint.py:96-128, 220-228`; `render.yaml:26-27` | Fixed |
| AUD-03 | Medium | OAuth credential is not verified | `app/services/auth_service.py:333-361`; `app/schemas/auth.py:12-22` | Fixed (Google login disabled) |
| AUD-04 | Medium | Public SSE resource exhaustion | `app/api/v1/live_wins.py:30-62`; `app/main.py:222` | Fixed |
| AUD-05 | Medium | Plaintext request log copied into image | `.dockerignore:1-16`; `Dockerfile:16`; `aviator_repro_before.log:2` | Fixed (build context excludes logs) |
| AUD-06 | Medium | Signing key reused for payout encryption | `app/services/data_encryption.py:21-28`; `app/services/wallet_service.py:97-106`; `app/config.py:16-18, 233-242` | Fixed in code; key provisioning required |
| AUD-07 | Low | Python dependency resolution is unpinned in Docker | `requirements.txt:1-19`; `Dockerfile:13-14`; `uv.lock` | Fixed (frozen lock install) |
| AUD-08 | Medium | Development database port binds to all host interfaces | `docker-compose.aviator.yml:17-20` | Fixed |
| AUD-09 | Low | Financial-order history has unbounded page size and no paging | `app/api/v1/bets.py:47-79` | Fixed |
| AUD-10 | Low | Synchronous database work blocks async handlers | `app/api/v1/cashier.py:40-59`; `app/api/v1/admin.py:141-159, 208-214` | Fixed |
| AUD-11 | Low | Login response exposes whether a phone is registered | `app/services/auth_service.py:383, 400`; `app/schemas/auth.py:27` | Fixed |
| AUD-12 | Low | Aviator UI tests fail before exercising assertions | `frontend/src/screens/AviatorPanelAction.test.mjs:128, 178`; `frontend/src/screens/AviatorPage.tsx:172, 626` | Fixed |
| AUD-13 | Low | Render connection-budget test disagrees with current blueprint | `tests/test_production_readiness_budget.py:33`; `render.yaml` | Fixed |

## Remediation update

Per the requested scope, **AUD-01 remains confirmed and unchanged**. AUD-02 through AUD-13 were addressed in the current working tree. Production now requires a dedicated keyring and each Render service references `sat-data-encryption-keyring`; the secret value must still be provisioned in Render before deployment. No key value is stored in this repository or shown here. Legacy payout and seed decryption remains available for migration.

The Docker build installs the frozen `uv.lock` resolution and pins uv and the Python Debian suite tag. The base image uses a mutable registry tag; exact digest pinning needs a verified registry digest and is not claimed here.

### AUD-01 — Fixed SMS OTP allows account takeover

**Problem and evidence:** `send_sms_otp` hashes a constant six-digit value instead of generating a per-request challenge (`auth_service.py:447-460`). The public `/account/sendSMS` route does not verify its `turnstileToken` (`auth.py:123-126`), and `/account/phone/sms/login` issues a full auth session after that challenge is accepted (`auth.py:111-120`). Reissuing a challenge resets its failed-attempt counter. The existing auth test asserts the same fixed value (`tests/test_auth.py:71-80`), so it currently preserves the insecure behavior.

**Impact:** Anyone who knows or guesses a user's phone number can authenticate as that user without access to the phone. The endpoint also accepts unauthenticated challenge writes for arbitrary phone numbers, which can consume database resources.

**Safe verification:** In the isolated local test database, create a test account, call the SMS-send route, then call SMS login without receiving a message. Verify that the fixed test value creates an authenticated cookie. Do not send requests to a deployed environment.

**Fix:** Disable SMS login until a real delivery provider is configured. Generate a cryptographically random code per challenge, persist only a keyed hash, deliver it through the provider, apply per-phone and per-IP limits, and atomically consume it while enforcing attempts across resends. Require the production challenge on both send and login routes.

```python
code = f"{secrets.randbelow(1_000_000):06d}"
challenge.code_hash = hmac.digest(otp_pepper, f"{phone}:{code}".encode(), "sha256")
await sms_provider.send(phone, code)
```

**Regression test:** Inject a fake SMS provider in a unit test; assert each request gets a different code, only the captured code can log in, the code is single-use, and resending cannot reset the attempt limit. Replace the test that asserts the fixed value.

### AUD-02 — Legacy WebSocket routes accept JWTs in URL parameters

**Problem and evidence:** `/ws` accepts a `token` query parameter and `/ws/og/ws/{acv}` accepts a token in the path (`endpoint.py:220-228`); `_serve` treats it as a normal access credential (`endpoint.py:96-128`). The production Render manifest enables API WebSocket routes (`render.yaml:26-27`). The frontend has a safer one-use ticket flow, but the legacy routes remain mounted.

**Impact:** URLs are commonly retained in proxy/access logs, traces, browser tooling, and diagnostics. A copied URL can expose a bearer access token until it expires or is revoked. The legacy path form is especially likely to be recorded as a request path.

**Safe verification:** Use a synthetic JWT and a local WebSocket test client. Confirm the legacy query/path routes accept it; confirm a one-use ticket works. No real account or token is needed.

**Fix:** Remove the legacy raw-token routes or reject them in every production environment. Require the existing short-lived, one-use WebSocket ticket on both API and gateway WebSocket endpoints.

```python
@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket, ticket: str | None = None):
    await _serve(websocket, None, ticket=ticket, require_ticket=True)
```

**Regression test:** Assert a valid access JWT supplied in a query string or path is rejected, while an issued ticket connects once and cannot be reused.

### AUD-03 — Google OAuth credential is treated as an identity without verification

**Problem and evidence:** The `loginType == "google"` branch uses `req.credential` directly as a `GOOGLE_OAUTH` identifier and issues an application token for the matching row; it does not verify the credential's signature, issuer, audience, expiry, or verified subject (`auth_service.py:333-361`). No Google audience setting or verifier was found. The current frontend does not call this mode, so the impact on existing production users is uncertain.

**Impact:** If this path is used with Google ID tokens, a captured credential can be replayed after its provider expiry because the backend never checks expiry. Arbitrary credentials can also be stored as Google identities. This becomes an account takeover risk if Google-backed accounts exist or are enabled.

**Safe verification:** In a local test, submit a malformed and an expired fake credential to the route and observe whether an app session is issued. Do not use a real Google credential or contact Google.

**Fix:** Disable this login mode until configured. When enabled, verify the token with a maintained OIDC library against the configured client ID, issuer, signature, expiry, and verified subject; persist the verified `sub`, not the raw credential.

```python
claims = verify_google_id_token(req.credential, audience=settings.GOOGLE_CLIENT_ID)
google_subject = claims["sub"]
```

**Regression test:** Reject unsigned, wrong-audience, expired, and wrong-issuer tokens; accept a valid token fixture and bind the account only to its verified subject.

### AUD-04 — Public live-wins SSE polls the database once per client

**Problem and evidence:** `/api/live-wins/stream` is public and each connected stream calls `_read_wins` through `asyncio.to_thread`, then repeats every two seconds (`live_wins.py:30-62`). There is no connection cap or shared polling loop. The router is mounted in `app.main` (`main.py:222`). The WebSocket gateway and cricket exchange SSE have connection bounds, but this endpoint does not.

**Impact:** A burst of connections can create a corresponding rate of database queries and threadpool work, consuming the small configured pool and degrading all API traffic. The data being streamed is privacy-masked; the issue is resource exhaustion.

**Safe verification:** Against the local test app, instrument `_read_wins`, connect a small number of local SSE clients, and confirm query count grows with each client. Stop at a modest count; do not load-test a remote environment.

**Fix:** Poll once per process (or through a shared cache/worker), fan out the cached snapshot to clients, and enforce a configurable connection cap with cleanup on disconnect.

**Regression test:** With several simultaneous local clients, assert the database read rate remains bounded by the shared poll interval and that new connections are rejected at the configured cap.

### AUD-05 — Docker images include local logs containing plaintext request credentials

**Problem and evidence:** The Dockerfile copies the whole build context (`Dockerfile:16`). `.dockerignore` excludes environment files but has no `*.log` rule (`.dockerignore:1-16`). The local `aviator_repro_before.log` contains a registration request with a plaintext `pwd` field and a phone-shaped value (`:2`); the value is not reproduced here. `.gitignore` excludes logs from Git, but Docker uses `.dockerignore`, not `.gitignore`.

**Impact:** The current local build context can embed debug request credentials and identifiers in image layers and registries. This also increases image size and retains sensitive artifacts longer than needed. The captured value appears in a local repro log; I did not establish that it is a live credential.

**Safe verification:** Inspect the local build context and, if building an isolated local image, check for the named repro log under `/app`. Do not publish that image or print the log contents.

**Fix:** Exclude logs from Docker and never capture passwords or full request bodies in debug repro logs.

```dockerignore
*.log
```

Remove existing log artifacts from any image build context. If any value was real or reused, rotate it.

**Regression test:** Build a local image from a fixture context containing a log file and assert the file is absent from the image. Add a secret-safe log test that ensures authentication request bodies are not emitted.

### AUD-06 — Payout encryption can reuse the JWT signing key

**Problem and evidence:** If neither `DATA_ENCRYPTION_KEYS` nor `WITHDRAWAL_ENCRYPTION_KEY` is configured, payout encryption derives a Fernet key from `SECRET_KEY` (`data_encryption.py:21-28`; `wallet_service.py:97-106`). Production validation does not require a separate data key (`config.py:233-242`). The Render manifest provisions `SECRET_KEY` but does not declare a data-encryption key. Out-of-band Render environment settings are not visible in this audit.

**Impact:** The same root secret can validate JWTs and decrypt payout bank details (and legacy game seeds). A compromise of one secret therefore crosses the authentication and stored-data boundaries; rotation also risks losing access to encrypted rows.

**Safe verification:** In local unit tests with an isolated settings object, omit the dedicated key and verify the fallback is selected. Do not inspect or print key values.

**Fix:** Provision a dedicated, rotation-safe keyring in production and reject startup if no separate key is configured. Keep the legacy key available only for decrypting existing rows during migration; re-encrypt them under the new key before retiring the old material.

```python
if self.ENVIRONMENT == "production" and not self.DATA_ENCRYPTION_KEYS:
    raise ValueError("A dedicated production data-encryption keyring is required")
```

**Regression test:** Assert production configuration without the dedicated keyring fails, while legacy encrypted records remain decryptable during migration and new records use the active key ID.

### AUD-07 — Docker resolves Python dependencies from unpinned lower bounds

**Problem and evidence:** `requirements.txt` and `pyproject.toml` specify minimum versions without upper bounds. Docker installs `requirements.txt` directly (`Dockerfile:13-14`) rather than using the committed exact `uv.lock` resolution.

**Impact:** Rebuilding the same source can install different Python dependency versions, including unreviewed major/minor releases or vulnerable versions. I did not identify a specific Python CVE because no Python advisory scanner was available.

**Safe verification:** Compare installed versions from two clean local builds at different times, or resolve the current requirements file offline and compare with `uv.lock`.

**Fix:** Make the container install from the checked-in lockfile (`uv sync --frozen --no-dev`, with a pinned uv tool version) or generate a fully pinned deployment requirements file. Pin the Python base image by digest for reproducible builds.

**Regression test:** In CI, build from the lockfile in frozen mode and fail if dependency resolution changes without a lockfile update.

### AUD-08 — Local Compose publishes PostgreSQL on every host interface

**Problem and evidence:** The local Aviator Compose file publishes PostgreSQL as `5432:5432` (`docker-compose.aviator.yml:18-19`). Docker defaults this to all host interfaces. The file uses development-only credentials, but the port is still reachable from other machines on the host network while the stack is running.

**Impact:** A workstation or shared development host can expose its local game database to adjacent network clients. This is a local development risk; it is not evidence that the managed production database is publicly exposed.

**Safe verification:** Run `docker compose -f docker-compose.aviator.yml config` locally and inspect the port binding; do not scan the host from another system.

**Fix:** Bind only to loopback or remove the host port mapping if host access is unnecessary.

```yaml
ports:
  - "127.0.0.1:5432:5432"
```

**Regression test:** Assert the rendered Compose configuration binds PostgreSQL to `127.0.0.1` only.

### AUD-09 — Financial-order history accepts unbounded limits and does not paginate

**Problem and evidence:** `/api/account/my/orders` accepts an untyped body dictionary and passes `pageSize` directly into SQL `LIMIT` for both deposits and withdrawals (`bets.py:47-79`). It neither bounds the value nor applies a page offset; the returned page is always the newest rows. A malformed or negative size can also produce a database error.

**Impact:** An authenticated user can request a very large result and force extra database reads/serialization; clients cannot retrieve later pages correctly.

**Safe verification:** In local tests, compare results for two `page` values and submit a very large or invalid `pageSize`; no large production request is needed.

**Fix:** Validate pagination with a schema and bounded `pageSize`, then apply the offset or cursor to both queries.

```python
class FinancialOrdersRequest(BaseModel):
    page: int = Field(default=1, ge=1)
    pageSize: int = Field(default=20, ge=1, le=100)
```

**Regression test:** Assert oversized sizes are rejected/capped, page 1 and page 2 do not return the same rows, and malformed input returns a validation response rather than a 500.

### AUD-10 — Async admin and webhook handlers perform synchronous database work inline

**Problem and evidence:** Async handlers call synchronous services directly: the payment webhook calls `WalletService.settle_gateway_deposit` (`cashier.py:40-59`), deposit review calls `AdminService.verify_deposit_utr` (`admin.py:141-159`), and withdrawal review calls `AdminService.review_withdrawal` (`admin.py:208-214`). Those services perform synchronous SQLAlchemy operations before the handlers await realtime notifications.

**Impact:** Slow database calls block the event loop for that API worker, delaying unrelated REST and WebSocket work. The exact impact depends on database latency and request concurrency.

**Safe verification:** In local tests, replace the service call with a controlled blocking test double and issue a concurrent `/health` request; measure whether it waits for the blocking call.

**Fix:** Move the synchronous service portion to `run_in_threadpool` (as other cashier paths already do) or make a route fully synchronous where it has no async work.

```python
result = await run_in_threadpool(
    WalletService.settle_gateway_deposit, db, order_id, reference, amount, currency
)
```

**Regression test:** With a delayed service double, verify a concurrent health request remains responsive while the operation runs.

### AUD-11 — Login responses reveal account registration state

**Problem and evidence:** Phone login returns a distinct “account not found” response and “invalid password” response (`auth_service.py:383, 400`). Password registration requires only six characters (`schemas/auth.py:27`). Production login uses Turnstile, which helps, but the repository has no shared per-IP/per-phone login throttle.

**Impact:** An attacker who can submit challenges can enumerate registered phone numbers and focus credential guessing on known accounts. Short passwords increase the risk for users who choose simple values.

**Safe verification:** In the local test app, compare the public responses for a nonexistent test phone and an existing test phone with a wrong password.

**Fix:** Return the same external login error for both cases, apply distributed per-IP and per-account throttling, and use a stronger minimum password length with breached/common-password screening. Keep Turnstile as an additional control.

**Regression test:** Assert the same status and response shape for both login failures, and assert repeated attempts hit a shared test limiter across simulated app instances.

### AUD-12 — Six Aviator UI tests fail before asserting product behavior

**Problem and evidence:** The frontend test run failed six tests in `AviatorPanelAction.test.mjs`. The helper calls `AviatorPage()` and recursively searches only the returned element tree for a `panel` prop (`:128, 178`). The page now renders `BetPanel` as a nested component (`AviatorPage.tsx:172, 626`); the helper does not render that nested component, so it throws while reading `props` before the test assertions. This is a test harness mismatch, not evidence of a runtime Aviator defect.

**Impact:** The round-binding and wallet-state tests do not currently protect their intended behavior, so regressions in those critical paths can go undetected.

**Safe verification:** Run the existing frontend unit-test command locally; the failing helper error occurs before any network access.

**Fix:** Render the page through a supported React test renderer or explicitly render nested components using a stable test harness. Avoid relying on React internals and unrendered component element trees.

**Regression test:** The six round-binding/state tests should execute their assertions against a fully rendered page and pass without reading React private internals.

### AUD-13 — Render connection-budget assertion is stale relative to the blueprint

**Problem and evidence:** `test_render_connection_budget_including_full_gateway_replacement` expects a current database connection total of 29 (`tests/test_production_readiness_budget.py:33`), but the current `render.yaml` settings calculate to 28. Its later capacity assertion remains within the configured 100-connection ceiling. The test fails on the mismatch.

**Impact:** The current test suite fails and does not clearly document whether 28 or 29 is the intended runtime allocation. The current lower count is not by itself evidence of database overcommit.

**Safe verification:** Recompute pool size plus overflow times instance count from the local `render.yaml`; the full local test run produced 28.

**Fix:** Decide the intended service/DB capacity and update either the blueprint or the assertion and its accompanying capacity documentation. Keep the replacement/migration/operator reserve check tied to that decision.

**Regression test:** Run this test after the change and assert the intended current total and replacement headroom from the same parsed blueprint.

## Phase 2 coverage notes

| Area | Result |
|---|---|
| Authentication, sessions, JWT, passwords | Applicable. Cookie/session controls are mostly sound; AUD-03 and AUD-11 are fixed. AUD-01 remains confirmed and unchanged per scope. |
| Authorization, IDOR, privilege escalation | Applicable. Admin routes inspected use `get_current_admin`; user order queries are scoped to `current_user.id`. No confirmed cross-user IDOR was found in the inspected routes. |
| SQL/NoSQL/command injection | Applicable. ORM queries and reviewed raw SQL use fixed statements/parameters. The subprocess use found is a fixed `git rev-parse` argument list; no shell execution from user input found. |
| XSS | Applicable. No `dangerouslySetInnerHTML` or equivalent unsafe HTML sink found in the frontend search. React text rendering is escaped. |
| SSRF | Applicable. Reviewed outbound provider URLs are configured constants or deployment settings; no user-controlled fetch target found. |
| Path traversal | Applicable. QR retrieval selects from a directory listing by exact filename match. No traversal issue found in that path. |
| File upload | Not applicable. No upload endpoint or `UploadFile` use found. |
| Unsafe deserialization | Not applicable in reviewed application paths. No pickle or unsafe YAML loader found; request bodies use JSON/Pydantic. |
| Rate limiting | Applicable. Password login now uses shared Redis IP and phone failure counters (AUD-11). The SMS challenge weakness remains under AUD-01 as explicitly excluded. |
| CORS / CSRF | Applicable. Exact-origin CORS is configured; unsafe cookie-authenticated requests require a trusted Origin. No concrete bypass was identified. |
| WebSocket / SSE auth | Applicable. Generic WebSockets now require one-use tickets (AUD-02). Public live-wins SSE remains public but uses one shared poller and a per-process cap (AUD-04). |
| Error leakage | Generic unhandled exceptions return a generic response. Validation responses include Pydantic error details; no cross-user data exposure was demonstrated. |
| Secrets / logs | Applicable. `.env` is ignored by Git and excluded from Docker; no `.env` history entry was found. Docker now excludes root and nested log files (AUD-05). No dedicated history secret scanner was available. |
| Dependencies | Applicable. Frontend lockfile audit is clean in the local offline advisory cache. Docker now installs frozen Python dependencies from `uv.lock` (AUD-07); no Python CVE scanner was available. |
| Containers / IAM / TLS | Applicable. Docker runs as UID 10001. Compose binds PostgreSQL to loopback (AUD-08). Render’s private networking, IAM, and TLS settings are managed outside the repository and could not be verified. |
| LLM / prompt injection / RAG | Not applicable. No LLM, RAG, or model-tool integration was found. |

## Phase 3 bug and reliability analysis

- Python tests exercise wallet idempotency, withdrawal lifecycle, refresh rotation, concurrency, game fairness, and WebSocket ticket behavior. The pre-remediation full run had two failures; focused post-remediation tests pass as recorded below.
- The Aviator test harness now expands its exported panel component, and all panel-action tests pass (AUD-12).
- Wallet ledger and withdrawal services use transaction/row-lock patterns, and refresh rotation and step-up consumption have concurrency tests. No additional concrete settlement race was confirmed in this review.
- The per-client SSE polling, event-loop blocking in reviewed webhook/admin paths, and unbounded order-history page size were fixed (AUD-04, AUD-09, AUD-10).
- No confirmed resource leak was found in the inspected WebSocket cleanup and queue code. The SSE cap gap is called out separately.

## Tests and scanners run

- **Python, before remediation:** `.venv\Scripts\python.exe -m pytest -q` against local PostgreSQL `sat_test`; **548 passed, 22 skipped, 2 failed, 1 warning** in 18m45s. Failures were one Redis integration test without `REDIS_URL` and the stale Render budget assertion.
- **Python, after remediation:** focused local regression set for production config, auth, payment/order history, WebSocket routing, and Render budget; **54 passed, 1 warning** in 93.81s.
- **Additional Python regressions:** `tests/test_live_wins_stream.py`, `tests/test_production_readiness_budget.py`, and `tests/test_production_config.py`; **27 passed, 1 warning** in 40.35s. The focused `test_auth.py` run above exercised the existing local SMS test unchanged; no SMS implementation or behavior was modified.
- **Frontend, after remediation:** `npm test` from `frontend`; **75 passed, 0 failed** in 2.38s. The narrower Aviator test file also passed **25/25**.
- **Compose validation:** `docker compose -f docker-compose.aviator.yml config --quiet` succeeded. Docker printed a local CLI config permission warning. Docker image inspection/build was unavailable because the Docker daemon pipe denied access.
- **Dependency scan:** `npm audit --offline --json` in `frontend`; **0 advisories** in the locally available advisory data. Offline mode avoided third-party access; advisory data may be stale. This does not cover Python packages.
- **Lint:** local `oxlint` over `frontend/src` completed and emitted React hook/ref and unused-variable warnings; it is not a security scanner.
- **Unavailable scanners:** `gitleaks`, `trivy`, `bandit`, `pip-audit`, `safety`, `semgrep`, and `ruff` were not installed. No Python known-CVE verdict or complete Git-history secret scan is claimed.
- No browser smoke or load tests were run because their scripts accept arbitrary target URLs and were not needed to inspect the local unit-test failures. No test was sent to production or a third-party service.

## Review limitations

- The repository had numerous modified and untracked files before the audit. This remediation pass preserved those pre-existing edits and made focused changes for AUD-02 through AUD-13. AUD-01 was deliberately left unchanged by request.
- Production environment values, external provider dashboards, Render/Vercel IAM and network settings, database state, and managed TLS configuration were not accessible. Secret values were not printed.
- The Render keyring environment group is declared but its secret value and migration of legacy payout/seed ciphertext must be provisioned and completed in the deployment environment. The mutable Python base-image tag still needs a verified digest if exact base-image reproducibility is required; the Docker daemon was inaccessible locally, so no digest was inferred.
- Render and Vercel deployment manifests are present, but no repository CI workflow configuration (for example, GitHub Actions, GitLab CI, or CircleCI) was found. An external CI system could not be assessed.
- `.env` is present locally but is ignored by Git and excluded from Docker. `git log` returned no `.env` path, but a dedicated full-history secret scan could not run because `gitleaks` was unavailable.
- Binary assets (images, audio, fonts, and QR artwork) were inventoried but not content-audited.
- The Redis-dependent Python test was not fully exercised because the approved run omitted Redis; the requested local-only rerun was rejected by the escalation flow.

## Prioritized fix plan

### Immediately

1. Disable the fixed-code SMS login path or replace it with real random OTP delivery, throttling, and atomic single-use verification (AUD-01).
2. Remove raw JWT WebSocket query/path compatibility and require one-use tickets (AUD-02).
3. Exclude logs from Docker context and stop recording plaintext authentication bodies; review whether the logged test credential was reused anywhere (AUD-05).
4. Add a shared polling loop and connection cap to live-wins SSE (AUD-04).
5. Disable Google login until provider token verification is implemented (AUD-03).

### This week

1. Provision and require dedicated production data-encryption keys, then migrate existing ciphertext safely (AUD-06).
2. Pin Python container dependencies to the lockfile and pin the base image (AUD-07).
3. Bind the Compose database to loopback (AUD-08).
4. Bound and paginate financial-order queries; move sync database work out of async handlers (AUD-09, AUD-10).
5. Align the Render connection-budget test with the intended pool allocation (AUD-13).

### Later

1. Normalize login errors, add distributed throttling, and improve minimum password policy (AUD-11).
2. Replace the Aviator test helper with a supported rendered-component harness and restore its behavioral coverage (AUD-12).
3. Add CI checks for the Python lockfile, dependency advisories, secret scanning, and the full local test suites. Verify managed TLS, IAM, and deployment network policy in the hosting control panels.
