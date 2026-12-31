"""store knowledge chunk embeddings

Revision ID: ca1c23005cd7
Revises: e4cb9bb75f1b
Create Date: 2026-12-31 13:20:21.370252
"""

from typing import Sequence

from alembic import op
import sqlalchemy as sa



revision: str = 'ca1c23005cd7'
down_revision: str | Sequence[str] | None = 'e4cb9bb75f1b'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    from pgvector.sqlalchemy import Vector

    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column("knowledge_chunks", sa.Column("embedding", Vector(384)))
    op.add_column("knowledge_chunks", sa.Column("embedding_model", sa.String(160)))
    op.create_check_constraint(
        "ck_knowledge_chunks_embedding_pair", "knowledge_chunks",
        "(embedding IS NULL) = (embedding_model IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_knowledge_chunks_embedding_pair", "knowledge_chunks", type_="check")
    op.drop_column("knowledge_chunks", "embedding_model")
    op.drop_column("knowledge_chunks", "embedding")
