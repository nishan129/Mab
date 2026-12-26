"""Populate the dedicated local sat_test database for SQL plan measurements."""

import argparse
import os
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from sqlalchemy.engine import make_url


ROOT = Path(__file__).resolve().parents[1]
MARKER = "sat-query-benchmark-v1"
IDLE_BALANCE = 100_000


def test_database_url():
    raw = os.getenv("TEST_DATABASE_URL") or dotenv_values(
        ROOT / ".env", interpolate=False
    ).get("TEST_DATABASE_URL")
    if not raw:
        raise RuntimeError("TEST_DATABASE_URL is required")
    url = make_url(raw)
    target = (url.get_backend_name(), url.host, url.port or 5432, url.database, url.username)
    if target != ("postgresql", "localhost", 5432, "sat_test", "english") or url.query:
        raise RuntimeError("Expected localhost:5432/sat_test as english, with no URL options")
    return url.set(drivername="postgresql+psycopg")


def connect_test_database():
    """Verify the server identity before returning a connection."""
    url = test_database_url()
    connection = psycopg.connect(
        host=url.host, port=5432, dbname=url.database, user=url.username,
        password=url.password, connect_timeout=5,
    )
    identity = connection.execute(
        "SELECT current_database(), host(inet_server_addr()), inet_server_port(), current_user"
    ).fetchone()
    if identity not in (("sat_test", "::1", 5432, "english"), ("sat_test", "127.0.0.1", 5432, "english")):
        connection.close()
        raise RuntimeError("Unexpected PostgreSQL server identity")
    connection.rollback()
    return connection


def seed_batch(db, first, last):
    # Each group of 100 has 5 heavy, 20 regular and 75 occasional players.
    with db.transaction():
        db.execute("SELECT pg_advisory_xact_lock(hashtext(%s), %s)", (MARKER, first))
        db.execute("""
            CREATE TEMP TABLE benchmark_candidates ON COMMIT DROP AS
            SELECT n, md5('sat-query-benchmark-v1:' || n)::uuid AS public_id,
                   mod(n - 1, 100) AS cohort
            FROM generate_series(%s::integer, %s::integer) AS series(n)
        """, (first, last))
        new = db.execute("""
            INSERT INTO users (user_id, nickname, channel, status, role, is_guest, age_verified, created_at)
            SELECT public_id, 'Benchmark ' || n, %s, 'ACTIVE', 'PLAYER', false, false,
                   timestamp '2026-12-25' - (180 + mod(n, 365)) * interval '1 day'
            FROM benchmark_candidates
            ON CONFLICT (user_id) DO NOTHING
        """, (MARKER,)).rowcount
        if not new:
            return False
        if new != last - first + 1:
            raise RuntimeError("Partial batch or UUID collision. Use the original batch boundaries.")
        db.execute("""
            INSERT INTO wallets (user_id, cash_balance, deposit_balance, withdrawable_balance,
                bonus_balance, wager_requirement, gullak_balance, frozen_withdrawal, frozen_game,
                total_deposited, deposit_count, total_withdrawn, withdrawal_count, lifetime_bet,
                lifetime_win, updated_at)
            SELECT u.id, %s, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, timestamp '2026-12-25'
            FROM benchmark_candidates c JOIN users u ON u.user_id = c.public_id
        """, (IDLE_BALANCE,))
        db.execute("""
            CREATE TEMP TABLE benchmark_people ON COMMIT DROP AS
            SELECT c.n, u.id AS user_id, w.id AS wallet_id,
                   CASE WHEN cohort < 5 THEN 600 WHEN cohort < 15 THEN 63
                        WHEN cohort < 25 THEN 62 ELSE 10 END AS bet_count,
                   CASE WHEN cohort < 5 THEN 120 WHEN cohort < 15 THEN 13
                        WHEN cohort < 25 THEN 12 ELSE 2 END AS payment_count
            FROM benchmark_candidates c
            JOIN users u ON u.user_id = c.public_id JOIN wallets w ON w.user_id = u.id
        """)
        db.execute("""
            CREATE TEMP TABLE benchmark_bets ON COMMIT DROP AS
            WITH events AS (
                SELECT p.*, event, nextval(pg_get_serial_sequence('bets', 'id')) AS bet_id,
                       row_number() OVER (ORDER BY n, event) AS ordinal,
                       (10 + (n + event * 13) % 191)::numeric AS stake,
                       timestamp '2026-12-25' -
                           (power(((n * 97 + event * 193) % 10000) / 10000.0, 2)
                            * interval '180 days') AS placed
                FROM benchmark_people p CROSS JOIN LATERAL generate_series(1, p.bet_count) AS e(event)
            )
            SELECT *, CASE WHEN ordinal % 5 = 0 THEN 0 WHEN ordinal % 2 = 0 THEN stake * 0.5
                           ELSE stake * 1.5 END AS payout
            FROM events
        """)
        db.execute("""
            INSERT INTO bets (id, user_id, provider_id, game_id, game_name, game_type, bet_amount,
                win_amount, refund_amount, actual_profit_loss, multiplier, status, idempotency_key,
                placed_at, settled_at)
            SELECT bet_id, user_id, 'INTERNAL',
                   (ARRAY['aviator','mini_roulette','road_crossing'])[1 + event % 3],
                   (ARRAY['Aviator','Mini Roulette','Road Crossing'])[1 + event % 3],
                   (ARRAY['AVIATOR','MINI_ROULETTE','ROAD_CROSSING'])[1 + event % 3],
                   stake, payout, 0, payout - stake, payout / stake, 'SETTLED',
                   'satbench-bet-' || n || '-' || event, placed, placed + interval '8 seconds'
            FROM benchmark_bets ORDER BY placed, bet_id
        """)
        db.execute("""
            CREATE TEMP TABLE benchmark_payments ON COMMIT DROP AS
            WITH events AS (
                SELECT p.*, event, 'satbench-pay-' || n || '-' || event AS order_id,
                       row_number() OVER (ORDER BY n, event) AS ordinal,
                       (100 + (n + event * 179) % 4900)::numeric AS amount,
                       timestamp '2026-12-25' -
                           ((n * 97 + event * 113) % 15552000) * interval '1 second' AS placed
                FROM benchmark_people p CROSS JOIN LATERAL generate_series(1, p.payment_count) AS e(event)
            )
            SELECT *, 'QBENCH' || lpad(n::text, 6, '0') || lpad(event::text, 3, '0') AS utr,
                      CASE WHEN ordinal % 2 = 0 THEN 'APPROVED' WHEN ordinal % 10 = 1 THEN 'PENDING'
                           WHEN ordinal % 10 = 3 THEN 'REJECTED' ELSE 'EXPIRED' END AS status
            FROM events
        """)
        db.execute("""
            INSERT INTO payment_orders (order_id, user_id, amount, currency, pay_channel, status,
                idempotency_key, expire_time, confirmed_at, created_at, utr_number, utr_submitted_at)
            SELECT order_id, user_id, amount, 'INR', 'UPI_PAYTM', status, order_id,
                   placed + interval '1 day', CASE WHEN status = 'APPROVED' THEN placed + interval '2 minutes' END,
                   placed, CASE WHEN status IN ('APPROVED', 'REJECTED') THEN utr END,
                   CASE WHEN status IN ('APPROVED', 'REJECTED') THEN placed + interval '1 minute' END
            FROM benchmark_payments ORDER BY placed, order_id
        """)
        db.execute("""
            INSERT INTO deposit_utr_claims (utr_normalized, claimed_at)
            SELECT utr, placed + interval '1 minute'
            FROM benchmark_payments WHERE status IN ('APPROVED', 'REJECTED')
        """)
        db.execute("""
            WITH movements AS (
                SELECT user_id, wallet_id, 'cash_balance' AS field, 'BET_DEBIT' AS entry_type,
                       -stake AS amount, 'BET' AS reference_type, bet_id::text AS reference_id, placed AS ts
                FROM benchmark_bets
                UNION ALL
                SELECT user_id, wallet_id, 'cash_balance', 'BET_PAYOUT',
                       payout, 'BET', bet_id::text, placed + interval '8 seconds'
                FROM benchmark_bets WHERE payout > 0
                UNION ALL
                SELECT user_id, wallet_id, field, 'DEPOSIT', amount, 'PAYMENT_ORDER', order_id,
                       placed + interval '2 minutes'
                FROM benchmark_payments CROSS JOIN (VALUES ('cash_balance'), ('deposit_balance')) AS bucket(field)
                WHERE status = 'APPROVED'
            ), balances AS (
                SELECT *, SUM(amount) OVER (
                    PARTITION BY wallet_id, field ORDER BY ts, entry_type, reference_id
                    ROWS UNBOUNDED PRECEDING
                ) + CASE WHEN field = 'cash_balance' THEN %s ELSE 0 END AS balance
                FROM movements
            ), saved AS (
                INSERT INTO wallet_ledger (user_id, wallet_id, transaction_id, field, entry_type,
                    amount, balance_before, balance_after, reference_type, reference_id, idempotency_key, created_at)
                SELECT user_id, wallet_id, 'satbench-' || entry_type || '-' || reference_id,
                       field, entry_type, amount, balance - amount, balance, reference_type, reference_id,
                       'satbench-' || entry_type || '-' || reference_id, ts
                FROM balances ORDER BY ts, entry_type, reference_id, field, wallet_id
                RETURNING wallet_id, field, entry_type, amount
            ), totals AS (
                SELECT wallet_id,
                       SUM(amount) FILTER (WHERE field = 'cash_balance') AS cash,
                       COALESCE(SUM(amount) FILTER (WHERE field = 'deposit_balance'), 0) AS deposited,
                       COUNT(*) FILTER (WHERE field = 'deposit_balance') AS deposits,
                       -SUM(amount) FILTER (WHERE entry_type = 'BET_DEBIT') AS staked,
                       COALESCE(SUM(amount) FILTER (WHERE entry_type = 'BET_PAYOUT'), 0) AS won
                FROM saved GROUP BY wallet_id
            )
            UPDATE wallets w
            SET cash_balance = %s + t.cash, deposit_balance = t.deposited, total_deposited = t.deposited,
                deposit_count = t.deposits, lifetime_bet = t.staked, lifetime_win = t.won
            FROM totals t WHERE w.id = t.wallet_id
        """, (IDLE_BALANCE, IDLE_BALANCE))
    return True


def verify(db, target):
    rows = db.execute("""
        WITH people AS (SELECT id FROM users WHERE channel = %s)
        SELECT (SELECT count(*) FROM people),
               (SELECT count(*) FROM wallets JOIN people ON people.id = wallets.user_id),
               (SELECT count(*) FROM bets JOIN people ON people.id = bets.user_id),
               (SELECT count(*) FROM wallet_ledger JOIN people ON people.id = wallet_ledger.user_id),
               (SELECT count(*) FROM payment_orders JOIN people ON people.id = payment_orders.user_id)
    """, (MARKER,)).fetchone()
    expected = (target, target, target * 50, target * 100, target * 10)
    print(dict(zip(("users", "wallets", "bets", "ledger", "payment_orders"), rows)), flush=True)
    if rows != expected:
        raise RuntimeError(f"Expected benchmark counts {expected}, got {rows}")
    db.rollback()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("sample", "full"))
    parser.add_argument("--reverse", action="store_true", help="Load batches in descending order")
    args = parser.parse_args()
    target = 1000 if args.phase == "sample" else 100_000
    batches = range(1, target + 1, 1000)
    if args.reverse:
        batches = reversed(batches)
    with connect_test_database() as db:
        for first in batches:
            last = min(first + 999, target)
            inserted = seed_batch(db, first, last)
            if last % 5000 == 0 or last == 1000:
                print(f"Through user {last:,} ({'loaded' if inserted else 'already present'})", flush=True)
        verify(db, target)


if __name__ == "__main__":
    main()
