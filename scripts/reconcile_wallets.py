"""Run python -m scripts.reconcile_wallets with a local PostgreSQL TEST_DATABASE_URL.

One JSON line per affected bucket, then a summary. A positive difference means
the wallet exceeds recorded movements. Never infer an opening credit from the
first balance_before, or offsetting gaps can disappear. No data is repaired.
"""
import json
import os
import re

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


REPORT = text("""
WITH movements AS (
    SELECT wallet_id, field, amount, balance_before, balance_after,
           lag(balance_after, 1, 0::numeric) OVER (PARTITION BY wallet_id, field ORDER BY id) AS previous
    FROM wallet_ledger
), totals AS (
    SELECT wallet_id, field, sum(amount) AS ledger_sum, count(*) AS entries,
           count(*) FILTER (WHERE balance_before <> previous
                            OR balance_after <> balance_before + amount) AS breaks
    FROM movements GROUP BY wallet_id, field
), comparison AS (
    SELECT w.id AS wallet_id, w.user_id, bucket.field, bucket.balance,
           coalesce(t.ledger_sum, 0) AS ledger_sum,
           bucket.balance - coalesce(t.ledger_sum, 0) AS difference,
           coalesce(t.entries, 0) AS entries, coalesce(t.breaks, 0) AS breaks
    FROM wallets w CROSS JOIN LATERAL (VALUES
        ('cash_balance', w.cash_balance), ('bonus_balance', w.bonus_balance),
        ('deposit_balance', w.deposit_balance), ('withdrawable_balance', w.withdrawable_balance),
        ('gullak_balance', w.gullak_balance), ('frozen_withdrawal', w.frozen_withdrawal),
        ('frozen_game', w.frozen_game)
    ) AS bucket(field, balance)
    LEFT JOIN totals t ON t.wallet_id = w.id AND t.field = bucket.field
)
SELECT * FROM comparison WHERE difference <> 0 OR breaks <> 0 ORDER BY wallet_id, field
""")


def main():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url or os.environ.get("DATABASE_URL", url) != url:
        raise SystemExit("Set TEST_DATABASE_URL and use the same value for DATABASE_URL")
    parsed = make_url(url)
    if (parsed.get_backend_name() != "postgresql" or parsed.query
            or parsed.host not in {"localhost", "127.0.0.1", "::1"}
            or not re.fullmatch(r"[A-Za-z0-9_]*test[A-Za-z0-9_]*", parsed.database or "", re.I)
            or os.getenv("PGHOSTADDR") or os.getenv("PGSERVICE")):
        raise SystemExit("Only a local PostgreSQL test database without connection overrides is allowed")
    engine = create_engine(parsed.set(drivername="postgresql+psycopg"))
    with engine.begin() as connection:
        connection.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        checked = connection.scalar(text("SELECT count(*) FROM wallets"))
        affected = gaps = 0
        last_wallet = None
        for row in connection.execution_options(stream_results=True).execute(REPORT).mappings():
            if last_wallet != row["wallet_id"]:
                affected += 1
                last_wallet = row["wallet_id"]
            gaps += 1
            print(json.dumps(dict(row), default=str))
        print(json.dumps({"wallets_checked": checked, "wallets_affected": affected, "bucket_gaps": gaps}))


if __name__ == "__main__":
    main()
