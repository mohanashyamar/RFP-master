"""Per-organization vector backend configuration and migration status.

Revision ID: 016
Revises: 015
Create Date: 2026-06-13

"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "016"
down_revision: Union[str, None] = "015"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS vector_backend_config (
            org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
            backend TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'PENDING',
            job_id TEXT,
            migrated_at TIMESTAMPTZ,
            error TEXT
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_vector_backend_config_status
            ON vector_backend_config (status)
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS vector_backend_config")
