"""Add audited Aviator bets, adapting the earlier empty Aviator table in place."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a73d2f9c4b10"
down_revision: Union[str, Sequence[str], None] = "f21c8b7d3a40"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "aviator_bets" not in inspector.get_table_names():
        op.create_table(
            "aviator_bets",
            sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
            sa.Column("user_id", sa.BigInteger(), nullable=False),
            sa.Column("round_id", sa.Integer(), nullable=False),
            sa.Column("panel", sa.Integer(), nullable=False),
            sa.Column("amount", sa.Numeric(18, 2), nullable=False),
            sa.Column("auto_cashout", sa.Numeric(10, 2), nullable=True),
            sa.Column("cashout_multiplier", sa.Numeric(10, 2), nullable=True),
            sa.Column("payout", sa.Numeric(18, 2), nullable=False, server_default="0"),
            sa.Column("status", sa.String(length=12), nullable=False, server_default="placed"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT",
                                    name="fk_aviator_bets_user_id_users"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("round_id", "user_id", "panel",
                                name="uq_aviator_bet_round_user_panel"),
        )
        op.create_index("ix_aviator_bets_round_id", "aviator_bets", ["round_id"])
        op.create_index("ix_aviator_bets_user_id", "aviator_bets", ["user_id"])
        op.create_index("ix_aviator_bets_user_created", "aviator_bets", ["user_id", "created_at"])
        op.create_check_constraint("ck_aviator_bet_panel", "aviator_bets", "panel IN (1, 2)")
        op.create_check_constraint("ck_aviator_bet_amount", "aviator_bets",
                                    "amount >= 1 AND amount <= 5000")
        op.create_check_constraint("ck_aviator_bet_auto_cashout", "aviator_bets",
                                    "auto_cashout IS NULL OR (auto_cashout >= 1.01 AND auto_cashout <= 5000)")
        op.create_check_constraint("ck_aviator_bet_status", "aviator_bets",
                                    "status IN ('placed', 'won', 'lost', 'cancelled')")
        return

    # Earlier Aviator builds created this empty table with legacy column names
    # and a partial active-bet index. Adapt it without dropping any user data.
    columns = {column["name"] for column in inspector.get_columns("aviator_bets")}
    legacy_panel_check = any(check.get("name") == "ck_aviator_bet_panel"
                             and "0" in str(check.get("sqltext", ""))
                             for check in inspector.get_check_constraints("aviator_bets"))
    if "auto" in columns and "auto_cashout" not in columns:
        op.alter_column("aviator_bets", "auto", new_column_name="auto_cashout")
    if "cashout_mult" in columns and "cashout_multiplier" not in columns:
        op.alter_column("aviator_bets", "cashout_mult", new_column_name="cashout_multiplier")
    if "payout" not in columns:
        op.add_column("aviator_bets", sa.Column("payout", sa.Numeric(18, 2), nullable=False,
                                                 server_default="0"))

    has_zero_panel = bind.execute(sa.text("SELECT EXISTS (SELECT 1 FROM aviator_bets WHERE panel = 0)")).scalar()
    if legacy_panel_check or has_zero_panel:
        bind.execute(sa.text("UPDATE aviator_bets SET panel = panel + 1 WHERE panel IN (0, 1)"))
    bind.execute(sa.text("UPDATE aviator_bets SET status = CASE lower(status) "
                         "WHEN 'active' THEN 'placed' WHEN 'open' THEN 'placed' WHEN 'pending' THEN 'placed' "
                         "WHEN 'cashed_out' THEN 'won' WHEN 'cashout' THEN 'won' "
                         "WHEN 'canceled' THEN 'cancelled' ELSE lower(status) END"))

    # Remove legacy checks and the partial uniqueness rule before installing
    # the requested two-panel constraint.
    inspector = sa.inspect(bind)
    for check in inspector.get_check_constraints("aviator_bets"):
        if check.get("name") in {"ck_aviator_bet_panel", "ck_aviator_bet_amount_positive",
                                  "ck_aviator_bet_amount", "ck_aviator_bet_auto_cashout",
                                  "ck_aviator_bet_status"}:
            op.drop_constraint(check["name"], "aviator_bets", type_="check")
    for index in inspector.get_indexes("aviator_bets"):
        if index.get("name") == "uq_aviator_active_bet_panel":
            op.drop_index(index["name"], table_name="aviator_bets")
    constraints = {item.get("name") for item in sa.inspect(bind).get_unique_constraints("aviator_bets")}
    if "uq_aviator_bet_round_user_panel" not in constraints:
        op.create_unique_constraint("uq_aviator_bet_round_user_panel", "aviator_bets",
                                    ["round_id", "user_id", "panel"])
    foreign_keys = sa.inspect(bind).get_foreign_keys("aviator_bets")
    if not any(fk.get("referred_table") == "users" and fk.get("constrained_columns") == ["user_id"]
               for fk in foreign_keys):
        op.create_foreign_key("fk_aviator_bets_user_id_users", "aviator_bets", "users",
                              ["user_id"], ["id"], ondelete="RESTRICT")
    # NOT VALID keeps any legacy historical row intact while PostgreSQL enforces
    # these rules for every new or updated wager.
    op.execute("ALTER TABLE aviator_bets ADD CONSTRAINT ck_aviator_bet_panel "
               "CHECK (panel IN (1, 2)) NOT VALID")
    op.execute("ALTER TABLE aviator_bets ADD CONSTRAINT ck_aviator_bet_amount "
               "CHECK (amount >= 1 AND amount <= 5000) NOT VALID")
    op.execute("ALTER TABLE aviator_bets ADD CONSTRAINT ck_aviator_bet_auto_cashout "
               "CHECK (auto_cashout IS NULL OR (auto_cashout >= 1.01 AND auto_cashout <= 5000)) NOT VALID")
    op.execute("ALTER TABLE aviator_bets ADD CONSTRAINT ck_aviator_bet_status "
               "CHECK (status IN ('placed', 'won', 'lost', 'cancelled')) NOT VALID")
    indexes = {index.get("name") for index in sa.inspect(bind).get_indexes("aviator_bets")}
    if "ix_aviator_bets_user_id" not in indexes:
        op.create_index("ix_aviator_bets_user_id", "aviator_bets", ["user_id"])
    if "ix_aviator_bets_round_id" not in indexes:
        op.create_index("ix_aviator_bets_round_id", "aviator_bets", ["round_id"])


def downgrade() -> None:
    # Bet rows and wallet ledger movements are financial audit data. Keep the
    # table when downgrading rather than deleting settled wagers or history.
    pass
