"""add hotel image url

Revision ID: b7d3a1c8e9f4
Revises: a69dd0239251
Create Date: 2026-07-03 13:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b7d3a1c8e9f4"
down_revision: Union[str, Sequence[str], None] = "a69dd0239251"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = [column["name"] for column in inspector.get_columns("hotels")]

    if "image_url" not in columns:
        op.add_column("hotels", sa.Column("image_url", sa.String(length=500), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = [column["name"] for column in inspector.get_columns("hotels")]

    if "image_url" in columns:
        op.drop_column("hotels", "image_url")
