"""Per-org document type reading instructions.

Revision ID: 028
Revises: 027
Create Date: 2026-06-15
"""

from __future__ import annotations

from typing import Sequence

from alembic import op

revision: str = "028"
down_revision: str | None = "027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS org_collection_prompts (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id TEXT NOT NULL REFERENCES organizations(org_id) ON DELETE CASCADE,
            corpus_type TEXT NOT NULL,
            label TEXT NOT NULL,
            preamble TEXT NOT NULL DEFAULT '',
            rerank_instruction TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_org_collection_corpus UNIQUE (org_id, corpus_type),
            CONSTRAINT chk_preamble_length CHECK (char_length(preamble) <= 2000),
            CONSTRAINT chk_rerank_length CHECK (char_length(rerank_instruction) <= 500)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_org_collection_prompts_org
            ON org_collection_prompts (org_id)
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS org_collection_prompts")
