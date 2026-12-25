"""Add email verification columns on users and auth_email_codes OTP table.

Revision ID: 038
Revises: 037
Create Date: 2026-12-25
"""

from __future__ import annotations

from alembic import op

revision: str = "038"
down_revision: str | None = "037"
branch_labels: str | None = None
depends_on: str | None = None

_REGRANT_SQL = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_app')
       AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_admin') THEN
        GRANT USAGE ON SCHEMA public TO smartd_app, smartd_admin;
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO smartd_app, smartd_admin;
        GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO smartd_app, smartd_admin;
    END IF;
END $$
"""


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE users
            ADD COLUMN IF NOT EXISTS email_verified BOOLEAN NOT NULL DEFAULT true,
            ADD COLUMN IF NOT EXISTS email_verified_at TIMESTAMPTZ
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS auth_email_codes (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            email TEXT NOT NULL,
            purpose TEXT NOT NULL,
            code_salt TEXT NOT NULL,
            code_hash TEXT NOT NULL,
            user_id UUID REFERENCES users(id) ON DELETE CASCADE,
            payload_json TEXT,
            attempts INTEGER NOT NULL DEFAULT 0,
            max_attempts INTEGER NOT NULL DEFAULT 5,
            expires_at TIMESTAMPTZ NOT NULL,
            consumed_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT chk_auth_email_codes_purpose CHECK (
                purpose IN ('signup_verify', 'password_reset')
            ),
            CONSTRAINT chk_auth_email_codes_attempts CHECK (attempts >= 0),
            CONSTRAINT chk_auth_email_codes_max_attempts CHECK (max_attempts > 0)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_auth_email_codes_email_purpose_created
            ON auth_email_codes (email, purpose, created_at DESC)
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_auth_email_codes_expires_at
            ON auth_email_codes (expires_at)
        """
    )

    # Pre-auth identity table: deny-by-default RLS, accessed only via bypass_rls=True
    op.execute("ALTER TABLE auth_email_codes ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE auth_email_codes FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS auth_email_codes_bypass_only ON auth_email_codes")
    op.execute(
        """
        CREATE POLICY auth_email_codes_bypass_only ON auth_email_codes
        FOR ALL
        USING (false)
        WITH CHECK (false)
        """
    )

    op.execute(_REGRANT_SQL)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS auth_email_codes_bypass_only ON auth_email_codes")
    op.execute("ALTER TABLE auth_email_codes NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE auth_email_codes DISABLE ROW LEVEL SECURITY")
    op.execute("DROP INDEX IF EXISTS idx_auth_email_codes_expires_at")
    op.execute("DROP INDEX IF EXISTS idx_auth_email_codes_email_purpose_created")
    op.execute("DROP TABLE IF EXISTS auth_email_codes")
    op.execute(
        """
        ALTER TABLE users
            DROP COLUMN IF EXISTS email_verified_at,
            DROP COLUMN IF EXISTS email_verified
        """
    )
