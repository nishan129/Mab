"""fix missing schema

Revision ID: c8ad3142a65c
Revises: c34e7a219b60
Create Date: 2026-12-05 21:43:29.406885

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c8ad3142a65c'
down_revision: Union[str, Sequence[str], None] = 'c34e7a219b60'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None
def _insp():
    # fresh inspector each time so results are never stale
    return sa.inspect(op.get_bind())

def _has_table(name: str) -> bool:
    return _insp().has_table(name)

def _has_index(table: str, name: str) -> bool:
    return any(i["name"] == name for i in _insp().get_indexes(table))

def _create_index(name, table, cols, unique=False):
    if not _has_index(table, name):
        op.create_index(name, table, cols, unique=unique)


def upgrade() -> None:
    if not _has_table('exchange_audit_log'):
        op.create_table('exchange_audit_log',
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

    if not _has_table('exchange_market_state'):
        op.create_table('exchange_market_state',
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

    if not _has_table('exchange_orders'):
        op.create_table('exchange_orders',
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
    _create_index('ix_exchange_orders_book_priority', 'exchange_orders',
                  ['match_id', 'market_type', 'selection', 'side', 'status', 'price', 'created_at', 'id'])
    _create_index('ix_exchange_orders_order_uuid', 'exchange_orders', ['order_uuid'], unique=True)
    _create_index('ix_exchange_orders_user_id', 'exchange_orders', ['user_id'])

    if not _has_table('exchange_matches'):
        op.create_table('exchange_matches',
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
    _create_index('ix_exchange_matches_market', 'exchange_matches',
                  ['match_id', 'market_type', 'selection', 'created_at'])
    _create_index('ix_exchange_matches_match_uuid', 'exchange_matches', ['match_uuid'], unique=True)

    # Index drops: IF EXISTS so a missing index doesn't abort the migration
    for idx in (
        'ix_cricket_bets_match_market_status',
        'ix_cricket_bets_match_status',
        'ix_lottery_bets_period_status',
        'ix_lottery_periods_game_status_end',
        'ix_lottery_periods_status_end',
        'uq_wallet_ledger_exchange_idempotency',
    ):
        op.execute(f'DROP INDEX IF EXISTS {idx}')

    # Widening NUMERIC is idempotent, so these are safe to repeat
    for col, old_p in [
        ('cash_balance', 15), ('deposit_balance', 15), ('withdrawable_balance', 15),
        ('bonus_balance', 15), ('wager_requirement', 15), ('gullak_balance', 15),
        ('frozen_withdrawal', 15), ('total_deposited', 15), ('total_withdrawn', 15),
        ('lifetime_bet', 15), ('lifetime_win', 15),
    ]:
        op.alter_column('wallets', col,
                        existing_type=sa.Numeric(precision=old_p, scale=2),
                        type_=sa.Numeric(precision=18, scale=2),
                        existing_nullable=False)
    op.alter_column('wallets', 'best_multiplier',
                    existing_type=sa.Numeric(precision=10, scale=2),
                    type_=sa.Numeric(precision=18, scale=2),
                    existing_nullable=True)
    op.alter_column('wallets', 'best_win',
                    existing_type=sa.Numeric(precision=15, scale=2),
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
    op.create_index(op.f('uq_wallet_ledger_exchange_idempotency'), 'wallet_ledger', ['reference_type', 'reference_id', 'txn_type', 'user_id', 'field'], unique=True, postgresql_where='(reference_type IS NOT NULL)')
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
