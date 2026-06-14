"""Vector database catalog table.

Revision ID: 019
Revises: 018
Create Date: 2026-06-14
"""

from __future__ import annotations

from typing import Sequence

from alembic import op

revision: str = "019"
down_revision: str | None = "018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS vector_db_catalog (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id TEXT REFERENCES organizations(org_id) ON DELETE CASCADE,
            db_type TEXT NOT NULL,
            hosting TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            display_name TEXT,
            endpoint TEXT,
            port INT,
            api_key_enc TEXT,
            connection_string_enc TEXT,
            collection_name TEXT,
            extra_config JSONB NOT NULL DEFAULT '{}'::jsonb,
            is_default BOOLEAN NOT NULL DEFAULT false,
            error_message TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            activated_at TIMESTAMPTZ,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT chk_vector_db_catalog_org_id_not_empty
                CHECK (org_id IS NULL OR length(trim(org_id)) > 0),
            CONSTRAINT chk_vector_db_catalog_db_type
                CHECK (db_type IN ('pgvector', 'chroma', 'qdrant')),
            CONSTRAINT chk_vector_db_catalog_hosting
                CHECK (hosting IN ('vendor', 'byod')),
            CONSTRAINT chk_vector_db_catalog_status
                CHECK (status IN ('active', 'deactivated', 'failed'))
        )
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_vector_db_catalog_default
            ON vector_db_catalog (COALESCE(org_id, ''), db_type)
            WHERE is_default = true
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_vector_db_catalog_org_status
            ON vector_db_catalog (org_id, status)
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS vector_db_catalog")
