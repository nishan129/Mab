"""merge heads

Revision ID: f724e7126577
Revises: 712b8f47aa93
Create Date: 2026-11-29 00:22:19.491211

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f724e7126577'
down_revision: Union[str, Sequence[str], None] = '712b8f47aa93'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
