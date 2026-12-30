# Phase 5 security verification

Scope covers the committed Phase 4 baseline, the SAT backend and frontend lockfiles, local test runs, and the proposed PostgreSQL role scripts. The JWT dependency follow-up is recorded below. Production databases, live payment providers, live SMS, and deployment control planes are outside the evidence.

## Original audit findings

| Finding | Status | Current evidence |
|---|---|---|
| AUD-01 Fixed SMS OTP | Fixed | [Auth routes](../../app/api/v1/auth.py#L92) expose password login and require Firebase phone proof for signup. [Firebase verification](../../app/services/firebase_phone.py#L45) checks the signed proof, project, provider, phone and freshness. [The dormant internal SMS service](../../app/services/sms_verification.py#L106) generates random codes and throttles sends and attempts independently. [Regression tests](../../tests/test_firebase_signup.py#L92) exercise legacy route removal. Live Firebase Console verification remains outside this pass. |
| AUD-02 WebSocket credentials in URLs | Fixed | [API and gateway routes](../../app/websocket/endpoint.py#L232) require one-use tickets. [Uvicorn logging filter](../../app/core/observability.py#L30) removes query strings from handshake logs. External ingress logs are unverified. |
| AUD-03 Unverified Google OAuth | Fixed | [Auth service](../../app/services/auth_service.py#L357) rejects Google customer login. Firebase phone proof has its own provider check. |
| AUD-04 Public SSE database exhaustion | Fixed | [Live-wins stream](../../app/api/v1/live_wins.py#L37) enforces a connection cap and shares a poller per process. [Tests](../../tests/test_live_wins_stream.py#L11) verify those behaviors. Production concurrency and capacity remain unmeasured. |
| AUD-05 Request credentials in repro logs | Fixed | [Docker context exclusions](../../.dockerignore#L8), [repro metadata-only logging](../../scripts/aviator_phase2_repro.py#L73), and [validation redaction](../../app/core/exceptions.py#L64) prevent the identified paths. Old image layers and managed logs are unverified. |
| AUD-06 JWT key reused for payout encryption | Partial | [Production settings](../../app/config.py#L254) require separate key material and [Render](../../render.yaml#L329) references a keyring. [Legacy key support](../../app/services/data_encryption.py#L24) remains for old ciphertext. Provisioning and migration of deployed values were unverified. |
| AUD-07 Floating Python dependencies in Docker | Fixed | [Dockerfile](../../Dockerfile#L13) installs using the frozen lockfile. The dependency advisories below are a separate finding. |
| AUD-08 Local Compose PostgreSQL exposed on all interfaces | Fixed | [Compose](../../docker-compose.aviator.yml#L19) binds the published PostgreSQL port to loopback. |
| AUD-09 Unbounded financial history pagination | Fixed | [Order history](../../app/api/v1/bets.py#L21) bounds page size and applies [offset and limit](../../app/api/v1/bets.py#L62) to the authenticated user's orders. |
| AUD-10 Blocking DB work in async admin/webhook routes | Fixed | Reviewed [payment webhook](../../app/api/v1/cashier.py#L60), [deposit verification](../../app/api/v1/admin.py#L143), and [withdrawal review](../../app/api/v1/admin.py#L210) move database work into the thread pool. |
| AUD-11 Password login reveals account existence | Fixed | [Credential handling](../../app/services/auth_service.py#L366) uses a shared error for missing accounts, missing credentials and incorrect passwords. This finding covers the response content. Timing equivalence was unverified. |
| AUD-12 Broken Aviator frontend test harness | Fixed | [Aviator panel tests](../../frontend/src/screens/AviatorPanelAction.test.mjs#L51) ran within the passing frontend suite. |
| AUD-13 Stale Render connection budget assertion | Fixed | [Capacity assertion](../../tests/test_production_readiness_budget.py#L9) accounts for gateway replacement. It models declared capacity. Actual managed connection limits are outside the evidence. |

## Phase controls

| Control | Status | Evidence |
|---|---|---|
| Daily spin and fantasy entitlements | Fixed | [Claim](../../app/services/reward_claims.py#L14) uses the [database composite primary key](../../alembic/versions/318aed920fb5_phase1_security.py#L31). [Spin draw](../../app/services/activity_service.py#L98) and [fantasy draw](../../app/services/fantasy_service.py#L144) are disabled by default and consume the entitlement in the wallet transaction. |
| Default admin seed and production seeding | Fixed | [Production seed guard](../../app/init_seed.py#L47) and [interactive admin bootstrap](../../scripts/bootstrap_admin.py#L28). |
| RBAC, own-wallet denial, admin MFA and audit | Fixed | [Per-action permissions](../../app/core/dependencies.py#L79), [role changes](../../app/services/admin_service.py#L233), [self-adjustment denial](../../app/services/admin_service.py#L382), [MFA verifier](../../app/services/admin_mfa.py#L52), and [append-only trigger](../../alembic/versions/62b911c78ab3_admin_access_controls.py#L23). [Regression tests](../../tests/test_security_phase2.py#L41) cover the current route matrix and representative cross-user requests. |
| Argon2id and legacy bcrypt | Fixed | [Password hashing](../../app/core/security.py#L6) uses Argon2id and still verifies bcrypt. [Login upgrade](../../app/services/auth_service.py#L393) compares the existing hash before writing a replacement. |
| Shared limits and absolute session expiry | Fixed | [Redis policies and atomic reservation](../../app/services/request_limits.py#L14) share account and IP limits. [Refresh rotation](../../app/services/auth_service.py#L62) retains the family deadline. Production Redis failure behavior was not exercised against deployed services. |
| Wallet transaction integrity | Fixed | [UTR key](../../app/models/payment.py#L58), [ledger idempotency](../../app/models/wallet.py#L102), and the [wallet lock and ledger insertion](../../app/services/wallet_ledger_service.py#L315) enforce the reviewed constraints and transaction boundaries. Test evidence applies to the exercised routes and commands. |
| Security headers, validation, docs and TLS | Fixed | [API security headers](../../app/core/http_security.py#L7), [browser CSP](../../frontend/src/proxy.ts#L18), [safe validation response](../../app/core/exceptions.py#L64), [production docs switch](../../app/main.py#L156) and [TLS settings](../../app/config.py#L279). Live TLS and provider integration remain unverified. |
| PostgreSQL roles | Partial | [Role bootstrap](../../scripts/sql/bootstrap_sat_roles.sql) and [explicit runtime grants](../../scripts/sql/grant_sat_runtime.sql) are ready for review. Deployment still needs separate credentials, ownership inventory and cutover. |
| Row-level security | Open | [Design only](row-level-security-design.md). Current user isolation is enforced by application authorization. |

## Dependency and secret findings

| Finding | Severity | Status | Evidence and next step |
|---|---|---|---|
| `python-jose==3.5.0` advisory | Critical package advisory | Fixed | [The backend lockfile](../../uv.lock#L1021) now uses PyJWT. [SAT JWT decoding](../../app/core/security.py#L87) enforces the configured algorithm and exact audience. [Firebase proof checking](../../app/services/firebase_phone.py#L65) pins RS256 and verifies the project issuer and audience. [CVE-2026-85394](https://github.com/advisories/GHSA-3qf3-8w2g-rqmx) |
| `ecdsa==0.19.2` advisory | High package advisory | Fixed | Replacing `python-jose` removed its `ecdsa` dependency from the [frozen backend lockfile](../../uv.lock#L1021) and local test environment. [CVE-2024-23342](https://github.com/advisories/GHSA-wj6h-64fc-37mp) |

The original Phase 5 Python audit reported two distinct advisories across 51 checked packages. The follow-up audit reported zero advisories and zero skipped packages across all 49 frozen backend runtime versions, including the conditional pins for other platforms. The frontend advisory audit reported zero findings both times.

Gitleaks 8.30.1 reported 16 generic matches across 212 commits reachable from local refs and reflogs, and eight generic matches in the tracked HEAD snapshot. The review found empty historical cricket-key slots in `.env.example:74–75` at `9424219d`, synthetic inputs in [auth tests](../../tests/test_auth.py#L55), and idempotency values in [wallet tests](../../tests/aviator/test_main_wallet_routing.py#L70) and [cricket verification](../../verify_cricket_system.py#L65). The scan identified no confirmed live secret. Its coverage is limited to the available local repository and detectable formats.

## Local verification

- **Role exercise:** PostgreSQL 18 on an isolated loopback instance. Alembic reached head as the restricted migration identity. Applying the grant script twice succeeded. Of 78 migrated tables, the three legacy tables without runtime callers remained inaccessible. All 16 rejection checks passed, covering DDL, migration-table updates, ledger and audit mutation, privileged role assumption, and access to a new table and routine. Readiness, synthetic signup, password login and an entitlement with wallet and ledger writes passed as the restricted runtime identity. The instance contained zero RLS-enabled tables. The test database and roles were removed.
- **Frontend:** 75 tests passed, and TypeScript checks passed. Chromium smoke passed on 29 routes with mocked API and captcha responses. It exercised security headers, nonce rotation, view navigation, signup gating and account route guards.
- **Opt-in gateway:** Mini Roulette's local WebSocket and wallet event integration test passed.
- **Full backend baseline:** 628 collected, 616 passed, eight failed and four opt-in tests skipped. The four opt-in tests passed separately in the targeted backend and Mini Roulette runs below.
- **Fixture correction rerun:** 30 passed, including all eight baseline failures. Only tests changed. [Production configuration](../../tests/test_production_config.py#L10), [WebSocket origin](../../tests/test_phase6_security.py#L6) and [Aviator engine](../../tests/aviator/test_engine_mode.py#L111) fixtures were updated to Phase 4's TLS configuration. [Aviator authenticated-user fixtures](../../tests/aviator/test_main_wallet_transactions.py#L676) now supply the session expiry required by the Phase 3 contract. The final fixtures were verified by targeted reruns.
- **Targeted backend concurrency:** 126 tests passed, including [concurrent daily rewards](../../tests/test_security_phase1.py#L122), [duplicate wallet debits and concurrent overdraft prevention](../../tests/test_wallet_core.py#L176), [concurrent lottery settlement](../../tests/test_lottery_phase8.py#L111), [PostgreSQL idempotency](../../tests/test_idempotency_postgres_concurrency.py#L17), and the optional PostgreSQL outbox checks.

## JWT dependency follow-up

Local compatibility checks verified access tokens, refresh tokens, both WebSocket ticket types, and a Firebase phone proof legitimately signed using the previous library. The [credential regression test](../../tests/aviator/test_credential_separation.py#L45) also covers missing expiry or subject claims and rejects a list-valued audience where SAT expects one exact string.

The full backend suite passed all 628 tests against disposable loopback PostgreSQL and local Redis DB 15, including the opt-in PostgreSQL idempotency and outbox tests and the Mini Roulette gateway test.

## Before production sign-off

Provision distinct production database identities and validate effective privileges and TLS in an approved staging environment before a credential cutover. Managed settings and live Firebase, SMS and payment flows remain unverified. RLS remains a separate proposal for approval.
