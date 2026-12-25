"""Nullable local passwords and single-use organization invitations.

Revision ID: 034
Revises: 033
Create Date: 2026-12-24
"""

from __future__ import annotations

from alembic import op

revision: str = "034"
down_revision: str | None = "033"
branch_labels: str | None = None
depends_on: str | None = None

_ORG_POLICY = """
    current_setting('app.current_org_id', true) <> ''
    AND org_id = current_setting('app.current_org_id', true)
"""


def upgrade() -> None:
    op.execute("ALTER TABLE users ALTER COLUMN password_hash DROP NOT NULL")
    op.execute(
        """
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS password_login_enabled BOOLEAN NOT NULL DEFAULT true
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS org_invitations (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id TEXT NOT NULL REFERENCES organizations(org_id) ON DELETE CASCADE,
            email TEXT NOT NULL,
            role TEXT NOT NULL,
            token_hash TEXT NOT NULL UNIQUE,
            expires_at TIMESTAMPTZ NOT NULL,
            accepted_at TIMESTAMPTZ,
            revoked_at TIMESTAMPTZ,
            invited_by TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_org_invitations_org_pending
            ON org_invitations (org_id, email)
            WHERE accepted_at IS NULL AND revoked_at IS NULL
        """
    )
    op.execute("ALTER TABLE org_invitations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE org_invitations FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS org_invitations_org_isolation ON org_invitations")
    op.execute(
        f"""
        CREATE POLICY org_invitations_org_isolation ON org_invitations
        FOR ALL
        USING ({_ORG_POLICY})
        WITH CHECK ({_ORG_POLICY})
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS org_invitations_org_isolation ON org_invitations")
    op.execute("DROP TABLE IF EXISTS org_invitations")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS password_login_enabled")
