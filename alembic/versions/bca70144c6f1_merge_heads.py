"""merge heads

Revision ID: bca70144c6f1
Revises: b5d7710f9a31, c8321a4e9d11
Create Date: 2026-11-30 01:04:00.997892

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'bca70144c6f1'
down_revision: Union[str, Sequence[str], None] = ('b5d7710f9a31', 'c8321a4e9d11')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
