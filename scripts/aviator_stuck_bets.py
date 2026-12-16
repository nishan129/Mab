"""Read-only report for Aviator bets that can no longer enter a live round."""
import argparse
import os

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url


def validated_url() -> str:
    value = os.getenv("TEST_DATABASE_URL")
    app_value = os.getenv("DATABASE_URL")
    if not value:
        raise SystemExit("Refusing query: TEST_DATABASE_URL is required.")
    if not app_value:
        raise SystemExit("Refusing query: DATABASE_URL must equal TEST_DATABASE_URL.")
    try:
        url, app_url = make_url(value), make_url(app_value)
    except Exception as exc:
        raise SystemExit("Refusing query: invalid database URL.") from exc
    if (url.get_backend_name() != "postgresql"
            or (url.host or "").lower() not in {"localhost", "127.0.0.1", "::1"}
            or "test" not in (url.database or "").lower()):
        raise SystemExit("Refusing query: use a local PostgreSQL database whose name contains 'test'.")
    identity = lambda item: (item.host, item.port, item.database, item.username)
    if identity(url) != identity(app_url):
        raise SystemExit("Refusing query: DATABASE_URL must match TEST_DATABASE_URL.")
    return url.set(drivername="postgresql+psycopg").render_as_string(hide_password=False)


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--dry-run", action="store_true",
    help="Required acknowledgement; this script only executes a read-only SELECT.")
args = parser.parse_args()
if not args.dry_run:
    parser.error("Only --dry-run is supported; this script never changes data.")

engine = create_engine(validated_url(), pool_pre_ping=True)
query = text("""
WITH current_round AS (
    SELECT max(round_id) AS round_id FROM aviator_round_history
)
SELECT b.id AS bet_id, b.user_id, b.round_id, r.state AS round_state, b.status,
       b.amount, b.created_at, now() - b.created_at AS age,
       EXISTS (
           SELECT 1 FROM wallet_ledger l
           WHERE l.user_id = b.user_id
             AND l.reference_type = 'AVIATOR_BET'
             AND l.reference_id = b.id::text
             AND l.entry_type = 'AVIATOR_BET_DEBIT'
             AND l.field = 'cash_balance'
       ) AS stake_debited,
       CASE
           WHEN b.status IN ('queued', 'pending')
             AND (r.state = 'CRASHED' OR b.round_id < current_round.round_id)
               THEN 'queued_round_crashed_or_obsolete'
           WHEN b.status = 'active'
             AND (r.state = 'CRASHED' OR b.round_id < current_round.round_id)
               THEN 'active_round_crashed'
       END AS recovery_candidate
FROM aviator_bets b
LEFT JOIN aviator_round_history r ON r.round_id = b.round_id
CROSS JOIN current_round
WHERE b.wallet_mode = 'main'
  AND (
      (b.status IN ('queued', 'pending')
       AND (r.state = 'CRASHED' OR b.round_id < current_round.round_id))
      OR (b.status = 'active'
          AND (r.state = 'CRASHED' OR b.round_id < current_round.round_id))
  )
ORDER BY b.round_id, b.id
""")
with engine.connect() as conn:
    with conn.begin():
        conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        print("database:", conn.execute(text("select current_database()")).scalar_one())
        rows = conn.execute(query).mappings().all()
        if not rows:
            print("No stuck Aviator bets found.")
        for row in rows:
            print(dict(row))
engine.dispose()
