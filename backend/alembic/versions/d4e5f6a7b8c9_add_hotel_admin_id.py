"""add_hotel_admin_id

Revision ID: d4e5f6a7b8c9
Revises: c1f2d3e4a5b6
Create Date: 2026-07-04 22:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, Sequence[str], None] = "c1f2d3e4a5b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("hotels", sa.Column("admin_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_hotels_admin_id_users", "hotels", "users", ["admin_id"], ["id"])


def downgrade() -> None:
    op.drop_constraint("fk_hotels_admin_id_users", "hotels", type_="foreignkey")
    op.drop_column("hotels", "admin_id")
