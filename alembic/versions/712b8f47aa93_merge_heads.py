"""merge heads

Revision ID: 712b8f47aa93
Revises: b703d3916a4f
Create Date: 2026-11-29 00:21:59.845845

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '712b8f47aa93'
down_revision: Union[str, Sequence[str], None] = 'b703d3916a4f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
