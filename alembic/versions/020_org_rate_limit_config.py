"""Per-organization rate limit configuration.

Revision ID: 020
Revises: 019
Create Date: 2026-06-14
"""

from __future__ import annotations

from typing import Sequence

from alembic import op

revision: str = "020"
down_revision: str | None = "019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS org_rate_limit_config (
            org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
            general_per_minute INT NOT NULL DEFAULT 120,
            login_per_minute INT NOT NULL DEFAULT 10,
            ingest_start_per_minute INT NOT NULL DEFAULT 10,
            ingest_org_start_per_minute INT NOT NULL DEFAULT 30,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT chk_org_rate_limit_general CHECK (general_per_minute >= 1),
            CONSTRAINT chk_org_rate_limit_login CHECK (login_per_minute >= 1),
            CONSTRAINT chk_org_rate_limit_ingest_start CHECK (ingest_start_per_minute >= 1),
            CONSTRAINT chk_org_rate_limit_ingest_org CHECK (ingest_org_start_per_minute >= 1)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS org_rate_limit_config")
