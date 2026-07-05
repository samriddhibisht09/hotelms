"""drop_hotel_image_url

Revision ID: c1f2d3e4a5b6
Revises: b7d3a1c8e9f4
Create Date: 2026-07-04 19:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c1f2d3e4a5b6"
down_revision: Union[str, Sequence[str], None] = "b7d3a1c8e9f4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_column("hotels", "image_url")


def downgrade() -> None:
    """Downgrade schema."""
    op.add_column("hotels", sa.Column("image_url", sa.String(length=500), nullable=True))
