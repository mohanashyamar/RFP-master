"""(collection, org_id) btree index on kb_chunks — HNSW is provisioned lazily per slice.

Revision ID: 002
Revises: 001
Create Date: 2026-06-13

"""

from typing import Sequence, Union

from alembic import op

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("DROP INDEX IF EXISTS kb_chunks_embedding_hnsw_idx")
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS kb_chunks_collection_org_idx
            ON kb_chunks (collection, org_id)
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS kb_chunks_collection_org_idx")
    op.execute("DROP INDEX IF EXISTS kb_chunks_embedding_hnsw_idx")
