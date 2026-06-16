"""Add user_id to api_keys for personal MCP keys.

Revision ID: 029
Revises: 028
Create Date: 2026-06-15
"""

from __future__ import annotations

from typing import Sequence

from alembic import op

revision: str = "029"
down_revision: str | None = "028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE api_keys
        ADD COLUMN IF NOT EXISTS user_id UUID REFERENCES users(id) ON DELETE SET NULL
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_api_keys_user_id ON api_keys (user_id)
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_api_keys_user_id")
    op.execute("ALTER TABLE api_keys DROP COLUMN IF EXISTS user_id")
