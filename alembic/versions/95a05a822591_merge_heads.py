"""merge heads

Revision ID: 95a05a822591
Revises: 91ad7e4c0f22
Create Date: 2026-12-04 20:16:18.220496

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '95a05a822591'
down_revision: Union[str, Sequence[str], None] = '91ad7e4c0f22'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
