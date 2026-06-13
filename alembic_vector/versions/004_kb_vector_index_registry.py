"""Vector ANN index registry and embedding_dim column on kb_chunks.

Revision ID: 004
Revises: 003
Create Date: 2026-06-13

"""

from typing import Sequence, Union

from alembic import op

revision: str = "004"
down_revision: Union[str, None] = "003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("DROP INDEX IF EXISTS kb_chunks_embedding_hnsw_idx")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS kb_vector_indexes (
            collection TEXT NOT NULL,
            org_id TEXT NOT NULL,
            embedding_dim INT NOT NULL,
            embedding_model TEXT NOT NULL DEFAULT '',
            index_name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'READY',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            PRIMARY KEY (collection, org_id, embedding_dim)
        )
        """
    )
    op.execute(
        """
        ALTER TABLE kb_chunks
        ADD COLUMN IF NOT EXISTS embedding_dim INT
        """
    )
    op.execute(
        """
        UPDATE kb_chunks
        SET embedding_dim = vector_dims(embedding)
        WHERE embedding IS NOT NULL AND embedding_dim IS NULL
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_kb_chunks_coll_org_dim
            ON kb_chunks (collection, org_id, embedding_dim)
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_kb_chunks_coll_org_dim")
    op.execute("ALTER TABLE kb_chunks DROP COLUMN IF EXISTS embedding_dim")
    op.execute("DROP TABLE IF EXISTS kb_vector_indexes")
