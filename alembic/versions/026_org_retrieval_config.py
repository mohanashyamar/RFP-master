"""Per-org retrieval tuning configuration.

Revision ID: 026
Revises: 025
Create Date: 2026-06-14
"""

from __future__ import annotations

from typing import Sequence

from alembic import op

revision: str = "026"
down_revision: str | None = "025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS org_retrieval_config (
            org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
            values JSONB NOT NULL DEFAULT '{}',
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS org_retrieval_config")
