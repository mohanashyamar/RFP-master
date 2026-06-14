"""Per-user MFA and password age columns.

Revision ID: 023
Revises: 022
Create Date: 2026-06-14
"""

from __future__ import annotations

from typing import Sequence

from alembic import op

revision: str = "023"
down_revision: str | None = "022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS password_changed_at TIMESTAMPTZ NOT NULL DEFAULT now()
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS user_mfa_totp (
            user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            secret_enc TEXT NOT NULL,
            verified BOOLEAN NOT NULL DEFAULT false,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            verified_at TIMESTAMPTZ
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS user_mfa_totp")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS password_changed_at")
