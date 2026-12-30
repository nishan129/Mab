# Row-level security proposal

**Status: design only.** Policies, schema changes, role switches and connection settings require a separate approved rollout.

## Pilot

Start with authenticated, read-only account data. Use the internal bigint `users.id` in the database and resolve public UUIDs through authorization before setting context. Candidate tables include `user_favorites`, `mail_messages` and `user_bag_items`, all of which have a direct `user_id` relationship. Validate index coverage for ownership filters and measure query plans before expanding the pilot.

Give the player query pool a dedicated role that neither owns tables nor has `BYPASSRLS`. For each request, after authentication, set the resolved ID using a bound argument to PostgreSQL `set_config` with its transaction-local flag. The policy evaluates the row's `user_id` against that transaction's validated context. A missing, empty or invalid context must deny access. Keep the transaction on one SQLAlchemy connection, re-establish verified context after any commit and prevent fallback to broader credentials. Clear context on both commit and rollback. A client-supplied header, query value or public UUID cannot select the database identity.

An application role can set session variables itself. Treat this technique as protection against missing row predicates, with application authorization and parameter binding still required. Keep player, operator and worker pools isolated by credential. A role that can assume a broader role could defeat the policy boundary.

## Expansion and exceptions

| Scope | Policy direction |
|---|---|
| `users`, `wallets`, `wallet_ledger`, `wallet_holds`, `payment_orders`, `payout_methods`, `withdrawal_orders` | Give players explicitly authorized owner reads. Keep wallet posting, settlement and financial review on existing service paths in separately authorized roles. Do not add player write permissions to ledger or balance columns. |
| `bets`, `aviator_bets`, `lottery_bets`, `fantasy_entries`, `daily_reward_claims`, `road_rounds` | Use direct owner filters for player reads. Review user-bound writes separately and check both existing rows and inserted or updated ownership. Keep cross-account settlement and reconciliation in worker roles. |
| `road_actions` and other children with indirect ownership | Prefer an ownership check against the parent row using its indexed key. Review policy dependencies and execution plans. Include indirect, missing and mismatched parents in tests. |
| Authentication, admin approvals, webhooks, public feeds, workers and migrations | Design narrow service-specific grants or policies. Login must resolve identity before establishing player context. Public recent-wins feeds should keep their masked projection. Workers still need cross-user settlement and outbox access. |

Use explicit policies per command and role. For writes, check both which rows are eligible and what ownership may be written. Restrict table owners to controlled migration access and review `FORCE ROW LEVEL SECURITY` on each pilot table. PostgreSQL owner and bypass behavior differs from ordinary application roles. [PostgreSQL row security policies](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)

## Approval and verification

Before activation, inventory each query and connection path that touches a pilot table, including authentication, admin, background tasks and any SQLAlchemy session that commits mid-request. Add two-user tests for reads, updates, inserts, ownership changes and indirect resources. Confirm that missing context, pooled connection reuse, errors and concurrent requests cannot expose another user's rows. Run admin approval, wallet concurrency, signup, outbox and worker tests with purpose-specific roles and compare latency and query plans with synthetic data.

Stage the pilot on a disposable clone. Verify rollback restores the previous application path, then seek approval for a reversible migration and a separately approved deployment.
