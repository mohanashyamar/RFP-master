"""Add user_passkeys, webauthn_challenges tables and users.deleted_at column.

Revision ID: 045
Revises: 044
Create Date: 2026-12-25
"""

from __future__ import annotations

from typing import Sequence

from alembic import op

revision: str = "045"
down_revision: str | None = "044"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE users
            ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS user_passkeys (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            credential_id TEXT NOT NULL UNIQUE,
            public_key TEXT NOT NULL,
            sign_count BIGINT NOT NULL DEFAULT 0,
            transports_json TEXT NOT NULL DEFAULT '[]',
            name TEXT NOT NULL DEFAULT 'Passkey',
            aaguid TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            last_used_at TIMESTAMPTZ
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_user_passkeys_user_id
            ON user_passkeys (user_id)
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS webauthn_challenges (
            challenge_hash TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            user_id UUID REFERENCES users(id) ON DELETE CASCADE,
            email TEXT,
            expires_at TIMESTAMPTZ NOT NULL,
            consumed_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_webauthn_challenges_expires_at
            ON webauthn_challenges (expires_at)
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_webauthn_challenges_expires_at")
    op.execute("DROP TABLE IF EXISTS webauthn_challenges")
    op.execute("DROP INDEX IF EXISTS idx_user_passkeys_user_id")
    op.execute("DROP TABLE IF EXISTS user_passkeys")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS deleted_at")
