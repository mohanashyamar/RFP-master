"""Per-organization ingest limits and webhook configuration.

Revision ID: 021
Revises: 020
Create Date: 2026-06-14
"""

from __future__ import annotations

from typing import Sequence

from alembic import op

revision: str = "021"
down_revision: str | None = "020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS org_ingest_config (
            org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
            chunk_quota BIGINT,
            max_file_bytes BIGINT,
            max_section_bytes BIGINT,
            max_concurrent_jobs INT,
            max_files_per_start INT,
            max_staged_bytes BIGINT,
            allowed_extensions JSONB,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT chk_org_ingest_chunk_quota CHECK (chunk_quota IS NULL OR chunk_quota >= 0),
            CONSTRAINT chk_org_ingest_max_file CHECK (max_file_bytes IS NULL OR max_file_bytes >= 1024),
            CONSTRAINT chk_org_ingest_max_section CHECK (max_section_bytes IS NULL OR max_section_bytes >= 1024),
            CONSTRAINT chk_org_ingest_concurrent CHECK (max_concurrent_jobs IS NULL OR max_concurrent_jobs >= 1),
            CONSTRAINT chk_org_ingest_max_files CHECK (max_files_per_start IS NULL OR max_files_per_start >= 1),
            CONSTRAINT chk_org_ingest_max_staged CHECK (max_staged_bytes IS NULL OR max_staged_bytes >= 1)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS org_webhook_config (
            org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
            webhook_url TEXT,
            webhook_secret_enc TEXT,
            timeout_seconds INT NOT NULL DEFAULT 10,
            max_attempts INT NOT NULL DEFAULT 3,
            backoff_seconds JSONB NOT NULL DEFAULT '[5, 30, 120]',
            enabled BOOLEAN NOT NULL DEFAULT true,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT chk_org_webhook_timeout CHECK (timeout_seconds >= 1 AND timeout_seconds <= 300),
            CONSTRAINT chk_org_webhook_max_attempts CHECK (max_attempts >= 1 AND max_attempts <= 20)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS org_webhook_config")
    op.execute("DROP TABLE IF EXISTS org_ingest_config")
