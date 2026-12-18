"""Cricket house-backed markets, selections and audit trail."""
from alembic import op

revision = "e1c34fd810b7"
down_revision = "d943b2a801fc"
branch_labels = depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE cricket_markets (
      id bigserial PRIMARY KEY, match_id varchar(64) NOT NULL,
      market_type text NOT NULL CHECK (market_type IN ('TOSS','MATCH_WINNER')),
      status text NOT NULL CHECK (status IN ('OPEN','SUSPENDED','SETTLED','VOID')),
      result_selection_id bigint, opens_at timestamptz NOT NULL, closes_at timestamptz NOT NULL,
      settled_at timestamptz, settled_by integer REFERENCES users,
      version integer NOT NULL DEFAULT 0, created_at timestamptz NOT NULL DEFAULT now(),
      UNIQUE(match_id,market_type));
    CREATE TABLE cricket_selections (
      id bigserial PRIMARY KEY, market_id bigint NOT NULL REFERENCES cricket_markets,
      code text NOT NULL, name text NOT NULL, odds_back numeric(8,2) NOT NULL,
      odds_lay numeric(8,2) NOT NULL CHECK (odds_lay >= odds_back),
      updated_at timestamptz NOT NULL, UNIQUE(market_id,code), UNIQUE(market_id,id));
    ALTER TABLE cricket_markets ADD CONSTRAINT fk_cricket_winner
      FOREIGN KEY(id,result_selection_id) REFERENCES cricket_selections(market_id,id);
    CREATE TABLE cricket_exchange_bets (
      id uuid PRIMARY KEY, user_id integer NOT NULL REFERENCES users, market_id bigint NOT NULL REFERENCES cricket_markets,
      selection_id bigint NOT NULL, side text NOT NULL CHECK(side IN ('BACK','LAY')),
      stake numeric(18,2) NOT NULL CHECK(stake>0), odds numeric(8,2) NOT NULL CHECK(odds>1.01),
      liability numeric(18,2) NOT NULL CHECK(liability>=0), potential_payout numeric(18,2) NOT NULL,
      status text NOT NULL CHECK(status IN ('OPEN','WON','LOST','VOID')),
      payout numeric(18,2), idempotency_key varchar(64) NOT NULL, request_hash varchar(64) NOT NULL,
      created_at timestamptz NOT NULL, settled_at timestamptz, UNIQUE(user_id,idempotency_key),
      FOREIGN KEY(market_id,selection_id) REFERENCES cricket_selections(market_id,id));
    CREATE INDEX ix_cxb_market ON cricket_exchange_bets(market_id,status);
    CREATE INDEX ix_cxb_history ON cricket_exchange_bets(user_id,created_at DESC,id DESC);
    CREATE INDEX ix_cxb_selection ON cricket_exchange_bets(selection_id,side,status);
    CREATE TABLE cricket_market_events (
      id bigserial PRIMARY KEY, market_id bigint NOT NULL REFERENCES cricket_markets,
      event_type text NOT NULL, actor text NOT NULL, payload jsonb NOT NULL, created_at timestamptz NOT NULL);
    CREATE FUNCTION reject_cricket_event_change() RETURNS trigger LANGUAGE plpgsql AS
      $$ BEGIN RAISE EXCEPTION 'Cricket market events are append-only'; END $$;
    CREATE TRIGGER cricket_event_immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON cricket_market_events
      FOR EACH STATEMENT EXECUTE FUNCTION reject_cricket_event_change();
    DO $$ BEGIN IF EXISTS (SELECT 1 FROM wallet_ledger WHERE reference_type='CRICKET_BET'
      AND reference_id ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
      GROUP BY reference_type, reference_id, entry_type HAVING count(*)>1)
      THEN RAISE EXCEPTION 'Duplicate CRICKET_BET ledger references'; END IF; END $$;
    CREATE UNIQUE INDEX uq_cricket_ledger_movement ON wallet_ledger(reference_type,reference_id,entry_type)
      WHERE reference_type='CRICKET_BET'
      AND reference_id ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$';
    """)


def downgrade():
    op.execute("""
    DROP INDEX uq_cricket_ledger_movement;
    DROP TABLE cricket_market_events;
    DROP FUNCTION reject_cricket_event_change();
    DROP TABLE cricket_exchange_bets;
    ALTER TABLE cricket_markets DROP CONSTRAINT fk_cricket_winner;
    DROP TABLE cricket_selections;
    DROP TABLE cricket_markets;
    """)
