"""kb_chunks table for pgvector dense index (data plane).

Revision ID: 001
Revises:
Create Date: 2026-06-09

"""

from typing import Sequence, Union

from alembic import op

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS kb_chunks (
            chunk_id TEXT PRIMARY KEY,
            org_id TEXT NOT NULL DEFAULT '',
            project_id TEXT NOT NULL DEFAULT '',
            collection TEXT NOT NULL,
            source TEXT NOT NULL,
            document_text TEXT NOT NULL,
            embedding vector,
            metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
            content_hash TEXT NOT NULL DEFAULT '',
            ingested_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_kb_chunks_collection ON kb_chunks (collection)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_kb_chunks_collection_source "
        "ON kb_chunks (collection, source)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_kb_chunks_org_project "
        "ON kb_chunks (org_id, project_id)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS kb_chunks")
