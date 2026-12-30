-- Run as sat_migrator after alembic upgrade head. Review this allowlist for each new migration.
BEGIN;

DO $$
BEGIN
    IF current_user <> 'sat_migrator' THEN
        RAISE EXCEPTION 'SAT runtime grants must be applied as sat_migrator';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_roles
        WHERE rolname = 'sat_runtime'
          AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolbypassrls OR rolreplication)
    ) THEN
        RAISE EXCEPTION 'sat_runtime has a prohibited PostgreSQL role attribute';
    END IF;
    IF pg_has_role('sat_runtime', 'sat_migrator', 'MEMBER') THEN
        RAISE EXCEPTION 'sat_runtime must not be a member of sat_migrator';
    END IF;
END
$$;

-- Keep future objects private. New runtime access must be explicitly reviewed
-- and added to the allowlist below after each migration.
ALTER DEFAULT PRIVILEGES FOR ROLE sat_migrator
    REVOKE ALL ON TABLES FROM PUBLIC, sat_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE sat_migrator
    REVOKE ALL ON SEQUENCES FROM PUBLIC, sat_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE sat_migrator
    REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC, sat_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE sat_migrator IN SCHEMA public
    REVOKE ALL ON TABLES FROM PUBLIC, sat_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE sat_migrator IN SCHEMA public
    REVOKE ALL ON SEQUENCES FROM PUBLIC, sat_runtime;
ALTER DEFAULT PRIVILEGES FOR ROLE sat_migrator IN SCHEMA public
    REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC, sat_runtime;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC, sat_runtime;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC, sat_runtime;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC, sat_runtime;

-- Runtime startup verifies the migration revision. The migration role is the only writer.
GRANT SELECT ON public.alembic_version, public.fantasy_matches TO sat_runtime;

-- Legacy game_sessions, rounds and cricket_key_usage_archive have no current runtime callers.

-- Immutable receipts, claims and logs. These grants allow INSERT ... RETURNING.
GRANT SELECT, INSERT ON
    public.audit_logs, public.aviator_wallet_ledger, public.cricket_market_events,
    public.daily_reward_claims, public.deposit_utr_claims, public.exchange_audit_log,
    public.fantasy_entries, public.mini_roulette_round_resolutions, public.revoked_tokens,
    public.road_actions, public.self_exclusions, public.user_gift_redemptions,
    public.vip_levels, public.wallet_ledger, public.wallet_transactions,
    public.withdrawal_ledger
TO sat_runtime;
-- AdminService fills the idempotency request key after the receipt row is flushed.
GRANT UPDATE (request_key) ON public.wallet_transactions TO sat_runtime;

-- Aviator retries lock action receipts. PostgreSQL requires UPDATE on at least
-- one column for SELECT FOR UPDATE, so the replay payload remains read-only.
GRANT SELECT, INSERT ON public.aviator_actions TO sat_runtime;
GRANT UPDATE (id) ON public.aviator_actions TO sat_runtime;

-- SAT APIs and workers share this runtime role. Row locks and writes on these
-- tables are part of signup, gameplay, settlement, payments and reconciliation.
GRANT SELECT, INSERT, UPDATE ON
    public.admin_authenticators, public.affiliate_commissions,
    public.aviator_auto_bet_settings, public.aviator_bet_history, public.aviator_bets,
    public.aviator_engine_epoch, public.aviator_game_state, public.aviator_projection_events,
    public.aviator_round_history, public.aviator_rounds, public.aviator_wallet_repairs,
    public.aviator_wallets, public.bets, public.cricket_bets, public.cricket_demo_match_state,
    public.cricket_exchange_bets, public.cricket_fantasy_snapshots, public.cricket_markets,
    public.cricket_matches, public.cricket_provider_sync_state, public.cricket_selections,
    public.daily_attendances, public.exchange_market_state, public.exchange_matches,
    public.exchange_orders, public.games, public.idempotency_records, public.leadership_epochs,
    public.lottery_bets, public.lottery_periods, public.mail_messages, public.mini_roulette_bets,
    public.mini_roulette_rounds, public.outbox_events, public.payment_methods,
    public.payment_orders, public.payout_methods, public.refresh_tokens,
    public.responsible_gambling_limits, public.road_resolutions, public.road_rounds,
    public.road_rulesets, public.sms_rate_buckets, public.sms_verification_challenges,
    public.step_up_tokens, public.user_credentials, public.user_vip_progress,
    public.users, public.wallet_holds, public.wallet_reconciliation_progress, public.wallets,
    public.withdrawal_orders
TO sat_runtime;

GRANT SELECT ON public.fantasy_contests, public.gift_codes, public.user_bag_items TO sat_runtime;
GRANT UPDATE (filled_spots) ON public.fantasy_contests TO sat_runtime;
GRANT UPDATE (used_count) ON public.gift_codes TO sat_runtime;
GRANT UPDATE (is_claimed) ON public.user_bag_items TO sat_runtime;

GRANT SELECT, INSERT ON public.user_favorites TO sat_runtime;
GRANT DELETE ON
    public.admin_authenticators, public.idempotency_records, public.payment_methods,
    public.sms_verification_challenges, public.user_favorites
TO sat_runtime;

-- Identity and serial sequences for writable tables only.
DO $$
DECLARE
    sequence_name text;
BEGIN
    FOR sequence_name IN
        SELECT format('%I.%I', n.nspname, s.relname)
        FROM pg_depend AS d
        JOIN pg_class AS s ON s.oid = d.objid AND s.relkind = 'S'
        JOIN pg_namespace AS n ON n.oid = s.relnamespace
        WHERE n.nspname = 'public'
          AND d.classid = 'pg_class'::regclass
          AND d.refclassid = 'pg_class'::regclass
          AND d.deptype IN ('a', 'i')
          AND has_table_privilege('sat_runtime', d.refobjid, 'INSERT')
    LOOP
        EXECUTE format('GRANT USAGE ON SEQUENCE %s TO sat_runtime', sequence_name);
    END LOOP;
END
$$;

DO $$
BEGIN
    IF has_database_privilege('sat_runtime', current_database(), 'CREATE')
       OR has_schema_privilege('sat_runtime', 'public', 'CREATE') THEN
        RAISE EXCEPTION 'sat_runtime has DDL privilege';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_class
        WHERE relnamespace = 'public'::regnamespace
          AND relowner = 'sat_runtime'::regrole
          AND relkind IN ('r', 'p', 'S', 'v', 'm', 'f')
    ) THEN
        RAISE EXCEPTION 'sat_runtime owns an object in public';
    END IF;
    IF EXISTS (
        SELECT 1 FROM pg_database
        WHERE datname = current_database() AND datdba = 'sat_runtime'::regrole
    ) THEN
        RAISE EXCEPTION 'sat_runtime owns the SAT database';
    END IF;
END
$$;

COMMIT;
