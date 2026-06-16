"""Per-org prompt configuration.

Revision ID: 027
Revises: 026
Create Date: 2026-06-15
"""

from __future__ import annotations

from typing import Sequence

from alembic import op

revision: str = "027"
down_revision: str | None = "026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS org_prompt_config (
            org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
            answer_system TEXT NOT NULL DEFAULT '',
            user_template TEXT NOT NULL DEFAULT '',
            mcp_instructions TEXT NOT NULL DEFAULT '',
            rerank_instruction TEXT NOT NULL DEFAULT '',
            context_profile TEXT NOT NULL DEFAULT '',
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT chk_org_rerank_length CHECK (char_length(rerank_instruction) <= 500)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS org_prompt_config")
