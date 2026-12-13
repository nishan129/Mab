"""sync database schema

Revision ID: b181109fec7f
Revises: 95a05a822591
Create Date: 2026-12-04 20:21:48.615555

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

def _insp():
    return sa.inspect(op.get_bind())  # fresh inspector each call, so no stale cache


def has_table(t):
    return t in _insp().get_table_names()


def has_column(t, c):
    return c in {x["name"] for x in _insp().get_columns(t)}


def has_index(t, name):
    return name in {x["name"] for x in _insp().get_indexes(t)}


def has_unique(t, name):
    return name in {x["name"] for x in _insp().get_unique_constraints(t)}


def create_table_if_missing(name, *args, **kw):
    if not has_table(name):
        op.create_table(name, *args, **kw)


def create_index_if_missing(name, table, cols, **kw):
    if has_table(table) and not has_index(table, name):
        op.create_index(name, table, cols, **kw)


def drop_index_if_exists(name, table):
    if has_table(table) and has_index(table, name):
        op.drop_index(name, table_name=table)


def add_column_if_missing(table, column):
    if not has_column(table, column.name):
        op.add_column(table, column)
        return True
    return False


def drop_column_if_exists(table, col):
    if has_column(table, col):
        op.drop_column(table, col)


def drop_unique_if_exists(table, name):
    if has_unique(table, name):
        op.drop_constraint(name, table, type_="unique")


def create_unique_if_missing(name, table, cols):
    if not has_unique(table, name):
        op.create_unique_constraint(name, table, cols)

# revision identifiers, used by Alembic.
revision: str = 'b181109fec7f'
down_revision: Union[str, Sequence[str], None] = '95a05a822591'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None





def upgrade() -> None:
    """Upgrade schema."""
    create_table_if_missing('exchange_audit_log',
        sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
        sa.Column('actor_type', sa.String(length=10), nullable=False),
        sa.Column('actor_id', sa.String(length=64), nullable=True),
        sa.Column('action', sa.String(length=50), nullable=False),
        sa.Column('entity_type', sa.String(length=40), nullable=False),
        sa.Column('entity_id', sa.String(length=100), nullable=False),
        sa.Column('before_json', sa.Text(), nullable=True),
        sa.Column('after_json', sa.Text(), nullable=True),
        sa.Column('ip_address', sa.String(length=45), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    create_table_if_missing('exchange_market_state',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('match_id', sa.String(length=64), nullable=False),
        sa.Column('market_type', sa.String(length=20), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('suspended_reason', sa.String(length=255), nullable=True),
        sa.Column('book_version', sa.BigInteger(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("status IN ('OPEN','SUSPENDED','SETTLED','VOID')", name='ck_exchange_market_state_status'),
        sa.ForeignKeyConstraint(['match_id'], ['cricket_matches.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('match_id', 'market_type', name='uq_exchange_market_state_match_market'),
    )
    create_table_if_missing('exchange_orders',
        sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
        sa.Column('order_uuid', sa.String(length=64), nullable=False),
        sa.Column('user_id', sa.BigInteger(), nullable=False),
        sa.Column('match_id', sa.String(length=64), nullable=False),
        sa.Column('market_type', sa.String(length=20), nullable=False),
        sa.Column('selection', sa.String(length=20), nullable=False),
        sa.Column('side', sa.String(length=4), nullable=False),
        sa.Column('price', sa.Numeric(precision=8, scale=3), nullable=False),
        sa.Column('stake', sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column('matched_stake', sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column('unmatched_stake', sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column('liability_reserved', sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('time_in_force', sa.String(length=3), nullable=False),
        sa.Column('idempotency_key', sa.String(length=128), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("side IN ('BACK','LAY')", name='ck_exchange_orders_side'),
        sa.CheckConstraint("status IN ('OPEN','PARTIALLY_MATCHED','MATCHED','CANCELLED','EXPIRED','SETTLED','VOID')", name='ck_exchange_orders_status'),
        sa.CheckConstraint("time_in_force IN ('GTC','IOC','FOK')", name='ck_exchange_orders_tif'),
        sa.CheckConstraint('matched_stake >= 0 AND matched_stake <= stake', name='ck_exchange_orders_matched_range'),
        sa.CheckConstraint('price >= 1.01 AND price <= 1000.000', name='ck_exchange_orders_price_range'),
        sa.CheckConstraint('stake > 0', name='ck_exchange_orders_stake_positive'),
        sa.CheckConstraint('unmatched_stake = stake - matched_stake', name='ck_exchange_orders_unmatched_consistent'),
        sa.ForeignKeyConstraint(['match_id'], ['cricket_matches.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'idempotency_key', name='uq_exchange_orders_user_idempotency'),
    )
    create_index_if_missing('ix_exchange_orders_book_priority', 'exchange_orders',
                            ['match_id', 'market_type', 'selection', 'side', 'status', 'price', 'created_at', 'id'], unique=False)
    create_index_if_missing('ix_exchange_orders_order_uuid', 'exchange_orders', ['order_uuid'], unique=True)
    create_index_if_missing('ix_exchange_orders_user_id', 'exchange_orders', ['user_id'], unique=False)

    create_table_if_missing('exchange_matches',
        sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), autoincrement=True, nullable=False),
        sa.Column('match_uuid', sa.String(length=64), nullable=False),
        sa.Column('match_id', sa.String(length=64), nullable=False),
        sa.Column('market_type', sa.String(length=20), nullable=False),
        sa.Column('selection', sa.String(length=20), nullable=False),
        sa.Column('back_order_id', sa.BigInteger(), nullable=True),
        sa.Column('lay_order_id', sa.BigInteger(), nullable=True),
        sa.Column('back_user_id', sa.BigInteger(), nullable=True),
        sa.Column('lay_user_id', sa.BigInteger(), nullable=True),
        sa.Column('counterparty_type', sa.String(length=8), nullable=False),
        sa.Column('price', sa.Numeric(precision=8, scale=3), nullable=False),
        sa.Column('matched_stake', sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column('settled_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("(back_order_id IS NOT NULL OR lay_order_id IS NOT NULL) AND ((counterparty_type = 'USER' AND back_order_id IS NOT NULL AND lay_order_id IS NOT NULL) OR (counterparty_type = 'HOUSE' AND ((back_order_id IS NULL) != (lay_order_id IS NULL))) )", name='ck_exchange_matches_sides'),
        sa.CheckConstraint("counterparty_type IN ('USER','HOUSE')", name='ck_exchange_matches_counterparty'),
        sa.CheckConstraint('matched_stake > 0', name='ck_exchange_matches_stake_positive'),
        sa.ForeignKeyConstraint(['back_order_id'], ['exchange_orders.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['back_user_id'], ['users.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['lay_order_id'], ['exchange_orders.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['lay_user_id'], ['users.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['match_id'], ['cricket_matches.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
    )
    create_index_if_missing('ix_exchange_matches_market', 'exchange_matches',
                            ['match_id', 'market_type', 'selection', 'created_at'], unique=False)
    create_index_if_missing('ix_exchange_matches_match_uuid', 'exchange_matches', ['match_uuid'], unique=True)

    drop_index_if_exists('ix_cricket_bets_match_market_status', 'cricket_bets')
    drop_index_if_exists('ix_cricket_bets_match_status', 'cricket_bets')
    drop_index_if_exists('ix_lottery_bets_period_status', 'lottery_bets')
    drop_index_if_exists('ix_lottery_periods_game_status_end', 'lottery_periods')
    drop_index_if_exists('ix_lottery_periods_status_end', 'lottery_periods')

    # ---- wallet_ledger ----
    if add_column_if_missing('wallet_ledger', sa.Column('transaction_id', sa.String(length=64), nullable=True)):
        op.execute("UPDATE wallet_ledger SET transaction_id = 'legacy-' || id::text WHERE transaction_id IS NULL")
        op.alter_column('wallet_ledger', 'transaction_id', existing_type=sa.String(length=64), nullable=False)

    if add_column_if_missing('wallet_ledger', sa.Column('field', sa.String(length=40), nullable=True)):
        if has_column('wallet_ledger', 'balance_type'):
            op.execute("UPDATE wallet_ledger SET field = balance_type WHERE field IS NULL")
        op.execute("UPDATE wallet_ledger SET field = 'cash' WHERE field IS NULL")
        op.alter_column('wallet_ledger', 'field', existing_type=sa.String(length=40), nullable=False)

    for col in ('amount', 'balance_before', 'balance_after'):
        op.alter_column('wallet_ledger', col,
                        existing_type=sa.NUMERIC(precision=15, scale=2),
                        type_=sa.Numeric(precision=18, scale=2),
                        existing_nullable=False)

    drop_index_if_exists('ix_wallet_ledger_balance_type', 'wallet_ledger')
    drop_index_if_exists('ix_wallet_ledger_wallet_bucket', 'wallet_ledger')
    drop_unique_if_exists('wallet_ledger', 'uq_wallet_ledger_idempotency')

    create_index_if_missing('ix_wallet_ledger_transaction_id', 'wallet_ledger', ['transaction_id'], unique=False)
    create_unique_if_missing('uq_wallet_ledger_idempotency_field', 'wallet_ledger',
                             ['wallet_id', 'idempotency_key', 'field'])
    create_unique_if_missing('uq_wallet_ledger_transaction_field', 'wallet_ledger',
                             ['transaction_id', 'field'])
    drop_column_if_exists('wallet_ledger', 'balance_type')

    # ---- wallets: widen numeric columns ----
    for col in ('cash_balance', 'deposit_balance', 'withdrawable_balance', 'bonus_balance',
                'wager_requirement', 'gullak_balance', 'frozen_withdrawal', 'total_deposited',
                'total_withdrawn', 'lifetime_bet', 'lifetime_win'):
        op.alter_column('wallets', col,
                        existing_type=sa.NUMERIC(precision=15, scale=2),
                        type_=sa.Numeric(precision=18, scale=2),
                        existing_nullable=False)
    op.alter_column('wallets', 'best_multiplier',
                    existing_type=sa.NUMERIC(precision=10, scale=2),
                    type_=sa.Numeric(precision=18, scale=2),
                    existing_nullable=True)
    op.alter_column('wallets', 'best_win',
                    existing_type=sa.NUMERIC(precision=15, scale=2),
                    type_=sa.Numeric(precision=18, scale=2),
                    existing_nullable=True)

def downgrade() -> None:
    """Downgrade schema."""
    # ### commands auto generated by Alembic - please adjust! ###
    op.alter_column('wallets', 'best_win',
               existing_type=sa.Numeric(precision=18, scale=2),
               type_=sa.NUMERIC(precision=15, scale=2),
               existing_nullable=True)
    op.alter_column('wallets', 'best_multiplier',
               existing_type=sa.Numeric(precision=18, scale=2),
               type_=sa.NUMERIC(precision=10, scale=2),
               existing_nullable=True)
    op.alter_column('wallets', 'lifetime_win',
               existing_type=sa.Numeric(precision=18, scale=2),
               type_=sa.NUMERIC(precision=15, scale=2),
               existing_nullable=False)
    op.alter_column('wallets', 'lifetime_bet',
               existing_type=sa.Numeric(precision=18, scale=2),
               type_=sa.NUMERIC(precision=15, scale=2),
               existing_nullable=False)
    op.alter_column('wallets', 'total_withdrawn',
               existing_type=sa.Numeric(precision=18, scale=2),
               type_=sa.NUMERIC(precision=15, scale=2),
               existing_nullable=False)
    op.alter_column('wallets', 'total_deposited',
               existing_type=sa.Numeric(precision=18, scale=2),
               type_=sa.NUMERIC(precision=15, scale=2),
               existing_nullable=False)
    op.alter_column('wallets', 'frozen_withdrawal',
               existing_type=sa.Numeric(precision=18, scale=2),
               type_=sa.NUMERIC(precision=15, scale=2),
               existing_nullable=False)
    op.alter_column('wallets', 'gullak_balance',
               existing_type=sa.Numeric(precision=18, scale=2),
               type_=sa.NUMERIC(precision=15, scale=2),
               existing_nullable=False)
    op.alter_column('wallets', 'wager_requirement',
               existing_type=sa.Numeric(precision=18, scale=2),
               type_=sa.NUMERIC(precision=15, scale=2),
               existing_nullable=False)
    op.alter_column('wallets', 'bonus_balance',
               existing_type=sa.Numeric(precision=18, scale=2),
               type_=sa.NUMERIC(precision=15, scale=2),
               existing_nullable=False)
    op.alter_column('wallets', 'withdrawable_balance',
               existing_type=sa.Numeric(precision=18, scale=2),
               type_=sa.NUMERIC(precision=15, scale=2),
               existing_nullable=False)
    op.alter_column('wallets', 'deposit_balance',
               existing_type=sa.Numeric(precision=18, scale=2),
               type_=sa.NUMERIC(precision=15, scale=2),
               existing_nullable=False)
    op.alter_column('wallets', 'cash_balance',
               existing_type=sa.Numeric(precision=18, scale=2),
               type_=sa.NUMERIC(precision=15, scale=2),
               existing_nullable=False)
    op.add_column('wallet_ledger', sa.Column('balance_type', sa.VARCHAR(length=32), autoincrement=False, nullable=False))
    op.drop_constraint('uq_wallet_ledger_transaction_field', 'wallet_ledger', type_='unique')
    op.drop_constraint('uq_wallet_ledger_idempotency_field', 'wallet_ledger', type_='unique')
    op.drop_index(op.f('ix_wallet_ledger_transaction_id'), table_name='wallet_ledger')
    op.create_unique_constraint(op.f('uq_wallet_ledger_idempotency'), 'wallet_ledger', ['wallet_id', 'idempotency_key'], postgresql_nulls_not_distinct=False)
    op.create_index(op.f('ix_wallet_ledger_wallet_bucket'), 'wallet_ledger', ['wallet_id', 'balance_type'], unique=False)
    op.create_index(op.f('ix_wallet_ledger_balance_type'), 'wallet_ledger', ['balance_type'], unique=False)
    op.alter_column('wallet_ledger', 'balance_after',
               existing_type=sa.Numeric(precision=18, scale=2),
               type_=sa.NUMERIC(precision=15, scale=2),
               existing_nullable=False)
    op.alter_column('wallet_ledger', 'balance_before',
               existing_type=sa.Numeric(precision=18, scale=2),
               type_=sa.NUMERIC(precision=15, scale=2),
               existing_nullable=False)
    op.alter_column('wallet_ledger', 'amount',
               existing_type=sa.Numeric(precision=18, scale=2),
               type_=sa.NUMERIC(precision=15, scale=2),
               existing_nullable=False)
    op.drop_column('wallet_ledger', 'field')
    op.drop_column('wallet_ledger', 'transaction_id')
    op.create_index(op.f('ix_lottery_periods_status_end'), 'lottery_periods', ['status', 'end_time'], unique=False)
    op.create_index(op.f('ix_lottery_periods_game_status_end'), 'lottery_periods', ['game_type', 'status', 'end_time'], unique=False)
    op.create_index(op.f('ix_lottery_bets_period_status'), 'lottery_bets', ['period_id', 'status'], unique=False)
    op.create_index(op.f('ix_cricket_bets_match_status'), 'cricket_bets', ['match_id', 'status'], unique=False)
    op.create_index(op.f('ix_cricket_bets_match_market_status'), 'cricket_bets', ['match_id', 'market_type', 'status'], unique=False)
    op.drop_index(op.f('ix_exchange_matches_match_uuid'), table_name='exchange_matches')
    op.drop_index('ix_exchange_matches_market', table_name='exchange_matches')
    op.drop_table('exchange_matches')
    op.drop_index(op.f('ix_exchange_orders_user_id'), table_name='exchange_orders')
    op.drop_index(op.f('ix_exchange_orders_order_uuid'), table_name='exchange_orders')
    op.drop_index('ix_exchange_orders_book_priority', table_name='exchange_orders')
    op.drop_table('exchange_orders')
    op.drop_table('exchange_market_state')
    op.drop_table('exchange_audit_log')
    # ### end Alembic commands ###
