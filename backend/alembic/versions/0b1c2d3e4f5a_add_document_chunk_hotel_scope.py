"""add_document_chunk_hotel_scope

Revision ID: 0b1c2d3e4f5a
Revises: f1a2b3c4d5e6
Create Date: 2026-07-13 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0b1c2d3e4f5a"
down_revision: Union[str, Sequence[str], None] = "f1a2b3c4d5e6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("document_chunks", sa.Column("hotel_id", sa.Integer(), nullable=True))
    op.add_column("document_chunks", sa.Column("document_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_document_chunks_hotel_id_hotels",
        "document_chunks",
        "hotels",
        ["hotel_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_document_chunks_document_id_hotel_documents",
        "document_chunks",
        "hotel_documents",
        ["document_id"],
        ["id"],
    )
    op.create_index(op.f("ix_document_chunks_hotel_id"), "document_chunks", ["hotel_id"], unique=False)
    op.create_index(op.f("ix_document_chunks_document_id"), "document_chunks", ["document_id"], unique=False)

    op.execute(
        """
        UPDATE document_chunks AS chunk
        SET
            document_id = doc.id,
            hotel_id = doc.hotel_id
        FROM hotel_documents AS doc
        WHERE chunk.source LIKE 'hotel_document:%'
          AND split_part(chunk.source, ':', 2) ~ '^[0-9]+$'
          AND split_part(chunk.source, ':', 2)::integer = doc.id
        """
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_document_chunks_document_id"), table_name="document_chunks")
    op.drop_index(op.f("ix_document_chunks_hotel_id"), table_name="document_chunks")
    op.drop_constraint("fk_document_chunks_document_id_hotel_documents", "document_chunks", type_="foreignkey")
    op.drop_constraint("fk_document_chunks_hotel_id_hotels", "document_chunks", type_="foreignkey")
    op.drop_column("document_chunks", "document_id")
    op.drop_column("document_chunks", "hotel_id")
