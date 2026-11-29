"""Retire MotoRace from the active game catalog."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c8321a4e9d11"
down_revision: Union[str, Sequence[str], None] = "dd84f33385af"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(sa.text(
        "UPDATE games SET status = 'INACTIVE' "
        "WHERE substr(lower(id), 1, 5) = 'moto_' "
        "OR substr(lower(id), 1, 9) = 'motorace_'"
    ))


def downgrade() -> None:
    op.execute(sa.text(
        "UPDATE games SET status = 'ACTIVE' "
        "WHERE substr(lower(id), 1, 5) = 'moto_' "
        "OR substr(lower(id), 1, 9) = 'motorace_'"
    ))
