"""Wave 3 & Wave 4 auth schema: return_to, social pending actions, OTP purpose, terms consent.

Revision ID: 039
Revises: 038
Create Date: 2026-12-25
"""

from __future__ import annotations

from alembic import op

revision: str = "039"
down_revision: str | None = "038"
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
    # Wave 3: carry validated relative return_to (?next=) through social & SSO attempts
    op.execute(
        """
        ALTER TABLE social_login_attempts
            ADD COLUMN IF NOT EXISTS return_to TEXT
        """
    )
    op.execute(
        """
        ALTER TABLE sso_login_attempts
            ADD COLUMN IF NOT EXISTS return_to TEXT
        """
    )

    # Wave 3: short-lived single-use pending actions for social account linking & unverified email OTP
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS social_pending_actions (
            token_hash TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            provider TEXT NOT NULL,
            subject TEXT NOT NULL,
            email TEXT,
            display_name TEXT,
            target_user_id UUID REFERENCES users(id) ON DELETE CASCADE,
            invite_id UUID,
            return_to TEXT,
            expires_at TIMESTAMPTZ NOT NULL,
            consumed_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT chk_social_pending_actions_kind CHECK (
                kind IN ('link_existing', 'verify_email')
            ),
            CONSTRAINT chk_social_pending_actions_provider CHECK (
                provider IN ('google', 'microsoft', 'github', 'apple')
            )
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_social_pending_actions_expires_at
            ON social_pending_actions (expires_at)
        """
    )
    op.execute("ALTER TABLE social_pending_actions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE social_pending_actions FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS social_pending_actions_bypass_only ON social_pending_actions")
    op.execute(
        """
        CREATE POLICY social_pending_actions_bypass_only ON social_pending_actions
        FOR ALL
        USING (false)
        WITH CHECK (false)
        """
    )

    # Wave 3: extend auth_email_codes purpose check constraint to allow social_email_verify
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

    # Wave 4: record Terms of Service / Privacy Policy acceptance on users
    op.execute(
        """
        ALTER TABLE users
            ADD COLUMN IF NOT EXISTS terms_accepted_at TIMESTAMPTZ,
            ADD COLUMN IF NOT EXISTS terms_version TEXT
        """
    )

    op.execute(_REGRANT_SQL)


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE users
            DROP COLUMN IF EXISTS terms_version,
            DROP COLUMN IF EXISTS terms_accepted_at
        """
    )
    op.execute(
        """
        DELETE FROM auth_email_codes
        WHERE purpose = 'social_email_verify'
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
                purpose IN ('signup_verify', 'password_reset')
            )
        """
    )
    op.execute("DROP POLICY IF EXISTS social_pending_actions_bypass_only ON social_pending_actions")
    op.execute("ALTER TABLE social_pending_actions NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE social_pending_actions DISABLE ROW LEVEL SECURITY")
    op.execute("DROP INDEX IF EXISTS idx_social_pending_actions_expires_at")
    op.execute("DROP TABLE IF EXISTS social_pending_actions")
    op.execute(
        """
        ALTER TABLE sso_login_attempts
            DROP COLUMN IF EXISTS return_to
        """
    )
    op.execute(
        """
        ALTER TABLE social_login_attempts
            DROP COLUMN IF EXISTS return_to
        """
    )
