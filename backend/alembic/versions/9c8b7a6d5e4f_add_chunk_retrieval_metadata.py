"""add chunk retrieval metadata

Revision ID: 9c8b7a6d5e4f
Revises: 0b1c2d3e4f5a
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "9c8b7a6d5e4f"
down_revision: Union[str, Sequence[str], None] = "0b1c2d3e4f5a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("document_chunks", sa.Column("document_type", sa.String(100), nullable=True))
    op.add_column("document_chunks", sa.Column("policy_category", sa.String(100), nullable=True))
    op.add_column("document_chunks", sa.Column("section_heading", sa.String(255), nullable=True))
    op.add_column("document_chunks", sa.Column("content_hash", sa.String(64), nullable=True))
    op.execute("UPDATE document_chunks SET content_hash = encode(sha256(convert_to(content, 'UTF8')), 'hex')")
    op.alter_column("document_chunks", "content_hash", nullable=False)
    op.drop_constraint("uq_document_chunks_source_content", "document_chunks", type_="unique")
    op.create_unique_constraint("uq_document_chunks_source_hash", "document_chunks", ["source", "content_hash"])
    op.create_index("ix_document_chunks_document_type", "document_chunks", ["document_type"])
    op.create_index("ix_document_chunks_policy_category", "document_chunks", ["policy_category"])
    op.create_index("ix_document_chunks_content_hash", "document_chunks", ["content_hash"])


def downgrade() -> None:
    op.drop_index("ix_document_chunks_content_hash", table_name="document_chunks")
    op.drop_index("ix_document_chunks_policy_category", table_name="document_chunks")
    op.drop_index("ix_document_chunks_document_type", table_name="document_chunks")
    op.drop_constraint("uq_document_chunks_source_hash", "document_chunks", type_="unique")
    op.create_unique_constraint("uq_document_chunks_source_content", "document_chunks", ["source", "content"])
    op.drop_column("document_chunks", "content_hash")
    op.drop_column("document_chunks", "section_heading")
    op.drop_column("document_chunks", "policy_category")
    op.drop_column("document_chunks", "document_type")
