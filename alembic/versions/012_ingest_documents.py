"""Per-org ingest document registry (stable identity across renames).

Revision ID: 012
Revises: 011
Create Date: 2026-06-10

"""

from typing import Sequence, Union

from alembic import op

revision: str = "012"
down_revision: Union[str, None] = "011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS ingest_documents (
            document_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id TEXT NOT NULL,
            project_id TEXT NOT NULL,
            source_key TEXT NOT NULL,
            doc_hash TEXT NOT NULL,
            ingested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            deleted_at TIMESTAMPTZ
        )
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS ingest_documents_active_source_idx
        ON ingest_documents (org_id, project_id, source_key)
        WHERE deleted_at IS NULL
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS ingest_documents_active_doc_hash_idx
        ON ingest_documents (org_id, project_id, doc_hash)
        WHERE deleted_at IS NULL
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ingest_documents_org_project_idx
        ON ingest_documents (org_id, project_id)
        WHERE deleted_at IS NULL
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ingest_documents_org_project_idx")
    op.execute("DROP INDEX IF EXISTS ingest_documents_active_doc_hash_idx")
    op.execute("DROP INDEX IF EXISTS ingest_documents_active_source_idx")
    op.execute("DROP TABLE IF EXISTS ingest_documents")
