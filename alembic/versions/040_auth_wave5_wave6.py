"""Wave 5 & Wave 6 auth schema: session metadata, auth lockouts, email-change/verify OTP purposes.

Revision ID: 040
Revises: 039
Create Date: 2026-12-25
"""

from __future__ import annotations

from alembic import op

revision: str = "040"
down_revision: str | None = "039"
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
        ALTER TABLE refresh_tokens
            ADD COLUMN IF NOT EXISTS user_agent TEXT,
            ADD COLUMN IF NOT EXISTS ip_address TEXT,
            ADD COLUMN IF NOT EXISTS last_used_at TIMESTAMPTZ NOT NULL DEFAULT now()
        """
    )

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS auth_lockouts (
            bucket_key TEXT PRIMARY KEY,
            failed_attempts INTEGER NOT NULL DEFAULT 0,
            locked_until TIMESTAMPTZ,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_auth_lockouts_locked_until
            ON auth_lockouts (locked_until)
        """
    )
    op.execute("ALTER TABLE auth_lockouts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE auth_lockouts FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS auth_lockouts_bypass_only ON auth_lockouts")
    op.execute(
        """
        CREATE POLICY auth_lockouts_bypass_only ON auth_lockouts
        FOR ALL
        USING (false)
        WITH CHECK (false)
        """
    )

    op.execute(
        """
        ALTER TABLE auth_email_codes
            DROP CONSTRAINT IF EXISTS chk_auth_email_codes_purpose
        """
    )
    op.execute(
        """
        ALTER TABLE auth_email_codes
            ADD CONSTRAINT chk_auth_email_codes_purpose CHECK (
                purpose IN (
                    'signup_verify',
                    'password_reset',
                    'social_email_verify',
                    'email_change',
                    'email_verify'
                )
            )
        """
    )

    op.execute(_REGRANT_SQL)


def downgrade() -> None:
    op.execute(
        """
        DELETE FROM auth_email_codes
        WHERE purpose IN ('email_change', 'email_verify')
        """
    )
    op.execute(
        """
        ALTER TABLE auth_email_codes
            DROP CONSTRAINT IF EXISTS chk_auth_email_codes_purpose
        """
    )
    op.execute(
        """
        ALTER TABLE auth_email_codes
            ADD CONSTRAINT chk_auth_email_codes_purpose CHECK (
                purpose IN ('signup_verify', 'password_reset', 'social_email_verify')
            )
        """
    )
    op.execute("DROP POLICY IF EXISTS auth_lockouts_bypass_only ON auth_lockouts")
    op.execute("ALTER TABLE auth_lockouts NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE auth_lockouts DISABLE ROW LEVEL SECURITY")
    op.execute("DROP INDEX IF EXISTS idx_auth_lockouts_locked_until")
    op.execute("DROP TABLE IF EXISTS auth_lockouts")
    op.execute(
        """
        ALTER TABLE refresh_tokens
            DROP COLUMN IF EXISTS last_used_at,
            DROP COLUMN IF EXISTS ip_address,
            DROP COLUMN IF EXISTS user_agent
        """
    )
