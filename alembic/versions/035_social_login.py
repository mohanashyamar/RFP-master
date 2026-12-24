"""Social login attempts and linked provider identities.

Revision ID: 035
Revises: 034
Create Date: 2026-12-24
"""

from __future__ import annotations

from alembic import op

revision: str = "035"
down_revision: str | None = "034"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS social_login_attempts (
            state_hash TEXT PRIMARY KEY,
            provider TEXT NOT NULL,
            nonce TEXT NOT NULL,
            code_verifier_enc TEXT NOT NULL,
            expires_at TIMESTAMPTZ NOT NULL,
            consumed_at TIMESTAMPTZ,
            CONSTRAINT chk_social_login_attempts_provider
                CHECK (provider IN ('google', 'microsoft', 'github', 'apple'))
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_social_login_attempts_expires
            ON social_login_attempts (expires_at)
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS user_social_identities (
            provider TEXT NOT NULL,
            subject TEXT NOT NULL,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            email TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            PRIMARY KEY (provider, subject),
            CONSTRAINT chk_user_social_identities_provider
                CHECK (provider IN ('google', 'microsoft', 'github', 'apple'))
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_user_social_identities_user
            ON user_social_identities (user_id)
        """
    )
    for table in ("social_login_attempts", "user_social_identities"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS user_social_identities")
    op.execute("DROP TABLE IF EXISTS social_login_attempts")
