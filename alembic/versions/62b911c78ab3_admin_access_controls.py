"""Store operator authenticators and prevent mutation of audit records."""

import sqlalchemy as sa
from alembic import op

revision = "62b911c78ab3"
down_revision = "318aed920fb5"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "admin_authenticators",
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("key_id", sa.String(64), nullable=False),
        sa.Column("encrypted_seed", sa.LargeBinary(), nullable=False),
        sa.Column("last_used_step", sa.BigInteger(), nullable=False),
        sa.Column("failure_count", sa.Integer(), nullable=False),
        sa.Column("failure_window_until", sa.DateTime()),
    )
    op.execute("""
        CREATE FUNCTION sat_reject_audit_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Audit records are append-only';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER sat_audit_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_logs
        FOR EACH STATEMENT EXECUTE FUNCTION sat_reject_audit_mutation()
    """)


def downgrade():
    op.execute("DROP TRIGGER sat_audit_append_only ON audit_logs")
    op.execute("DROP FUNCTION sat_reject_audit_mutation()")
    op.drop_table("admin_authenticators")
