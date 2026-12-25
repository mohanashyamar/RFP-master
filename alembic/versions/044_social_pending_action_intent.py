"""Add intent and terms_version columns to social_pending_actions.

Revision ID: 044
Revises: 043
Create Date: 2026-12-25
"""

from __future__ import annotations

from typing import Sequence

from alembic import op

revision: str = "044"
down_revision: str | None = "043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE social_pending_actions
            ADD COLUMN IF NOT EXISTS intent TEXT NOT NULL DEFAULT 'login'
        """
    )
    op.execute(
        """
        ALTER TABLE social_pending_actions
            ADD COLUMN IF NOT EXISTS terms_version TEXT
        """
    )
    op.execute(
        """
        ALTER TABLE social_pending_actions
            DROP CONSTRAINT IF EXISTS chk_social_pending_actions_intent
        """
    )
    op.execute(
        """
        ALTER TABLE social_pending_actions
            ADD CONSTRAINT chk_social_pending_actions_intent
            CHECK (intent IN ('login', 'signup'))
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE social_pending_actions
            DROP CONSTRAINT IF EXISTS chk_social_pending_actions_intent
        """
    )
    op.execute(
        """
        ALTER TABLE social_pending_actions
            DROP COLUMN IF EXISTS terms_version
        """
    )
    op.execute(
        """
        ALTER TABLE social_pending_actions
            DROP COLUMN IF EXISTS intent
        """
    )
