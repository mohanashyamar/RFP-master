"""Section 2 identity hardening: user_identities, single-use exchange tokens,
SAML metadata pinning, SSO admin/JIT rules, MFA replay protection and recovery codes.

Revision ID: 036
Revises: 035
Create Date: 2026-12-25
"""

from __future__ import annotations

from alembic import op

revision: str = "036"
down_revision: str | None = "035"
branch_labels: str | None = None
depends_on: str | None = None

_ORG_POLICY = """
    current_setting('app.current_org_id', true) <> ''
    AND org_id = current_setting('app.current_org_id', true)
"""

_BYPASS_ONLY_TABLES = (
    "sso_login_attempts",
    "saml_seen_assertions",
    "social_login_attempts",
    "user_social_identities",
    "consumed_exchange_tokens",
    "user_mfa_recovery_codes",
)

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
    # Step 3 (G11): Stable SSO identity table keyed by (issuer, subject)
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS user_identities (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            org_id TEXT NOT NULL REFERENCES organizations(org_id) ON DELETE CASCADE,
            issuer TEXT NOT NULL,
            subject TEXT NOT NULL,
            email_at_link TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_user_identities_issuer_subject UNIQUE (issuer, subject)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_user_identities_user_org
            ON user_identities (user_id, org_id)
        """
    )
    op.execute("ALTER TABLE user_identities ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE user_identities FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS user_identities_org_isolation ON user_identities")
    op.execute(
        f"""
        CREATE POLICY user_identities_org_isolation ON user_identities
        FOR ALL
        USING ({_ORG_POLICY})
        WITH CHECK ({_ORG_POLICY})
        """
    )

    # Step 4 (G14): Single-use SSO and social exchange token consumption log
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS consumed_exchange_tokens (
            jti TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            expires_at TIMESTAMPTZ NOT NULL,
            consumed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT chk_consumed_exchange_tokens_kind CHECK (kind IN ('sso', 'social'))
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_consumed_exchange_tokens_expires
            ON consumed_exchange_tokens (expires_at)
        """
    )
    op.execute("ALTER TABLE consumed_exchange_tokens ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE consumed_exchange_tokens FORCE ROW LEVEL SECURITY")

    # Step 4 (G15) & Step 6 (G19, G21): SAML metadata pinning, SSO admin presets, test-login gate & JIT
    op.execute(
        """
        ALTER TABLE org_sso_config
            ADD COLUMN IF NOT EXISTS provider_preset TEXT,
            ADD COLUMN IF NOT EXISTS pinned_idp_entity_id TEXT,
            ADD COLUMN IF NOT EXISTS pinned_idp_sso_url TEXT,
            ADD COLUMN IF NOT EXISTS pinned_idp_certs_json TEXT,
            ADD COLUMN IF NOT EXISTS pinned_idp_prev_certs_json TEXT,
            ADD COLUMN IF NOT EXISTS metadata_pinned_at TIMESTAMPTZ,
            ADD COLUMN IF NOT EXISTS metadata_refreshed_at TIMESTAMPTZ,
            ADD COLUMN IF NOT EXISTS cert_change_alert TEXT,
            ADD COLUMN IF NOT EXISTS last_test_succeeded_at TIMESTAMPTZ,
            ADD COLUMN IF NOT EXISTS last_test_user_id TEXT,
            ADD COLUMN IF NOT EXISTS jit_enabled BOOLEAN NOT NULL DEFAULT false,
            ADD COLUMN IF NOT EXISTS jit_allowed_domains_json TEXT,
            ADD COLUMN IF NOT EXISTS jit_default_role TEXT NOT NULL DEFAULT 'member'
        """
    )
    op.execute("ALTER TABLE org_sso_config ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE org_sso_config FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS org_sso_config_org_isolation ON org_sso_config")
    op.execute(
        f"""
        CREATE POLICY org_sso_config_org_isolation ON org_sso_config
        FOR ALL
        USING ({_ORG_POLICY})
        WITH CHECK ({_ORG_POLICY})
        """
    )

    # Step 5 (G9, G10): TOTP replay prevention & one-time hashed recovery codes
    op.execute(
        """
        ALTER TABLE user_mfa_totp
            ADD COLUMN IF NOT EXISTS last_totp_step BIGINT
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS user_mfa_recovery_codes (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            code_hash TEXT NOT NULL,
            used_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_user_mfa_recovery_codes_user
            ON user_mfa_recovery_codes (user_id)
        """
    )
    op.execute("ALTER TABLE user_mfa_recovery_codes ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE user_mfa_recovery_codes FORCE ROW LEVEL SECURITY")

    # Step 4 (G20): Explicit deny-by-default policies for bypass-only identity tables
    for table in _BYPASS_ONLY_TABLES:
        policy = f"{table}_bypass_only"
        op.execute(f"DROP POLICY IF EXISTS {policy} ON {table}")
        op.execute(
            f"""
            CREATE POLICY {policy} ON {table}
            FOR ALL
            USING (false)
            WITH CHECK (false)
            """
        )

    op.execute(_REGRANT_SQL)


def downgrade() -> None:
    for table in ("sso_login_attempts", "saml_seen_assertions", "social_login_attempts", "user_social_identities"):
        op.execute(f"DROP POLICY IF EXISTS {table}_bypass_only ON {table}")

    op.execute("DROP POLICY IF EXISTS user_mfa_recovery_codes_bypass_only ON user_mfa_recovery_codes")
    op.execute("DROP TABLE IF EXISTS user_mfa_recovery_codes")
    op.execute("ALTER TABLE user_mfa_totp DROP COLUMN IF EXISTS last_totp_step")

    op.execute("DROP POLICY IF EXISTS org_sso_config_org_isolation ON org_sso_config")
    op.execute("ALTER TABLE org_sso_config NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE org_sso_config DISABLE ROW LEVEL SECURITY")
    op.execute(
        """
        ALTER TABLE org_sso_config
            DROP COLUMN IF EXISTS jit_default_role,
            DROP COLUMN IF EXISTS jit_allowed_domains_json,
            DROP COLUMN IF EXISTS jit_enabled,
            DROP COLUMN IF EXISTS last_test_user_id,
            DROP COLUMN IF EXISTS last_test_succeeded_at,
            DROP COLUMN IF EXISTS cert_change_alert,
            DROP COLUMN IF EXISTS metadata_refreshed_at,
            DROP COLUMN IF EXISTS metadata_pinned_at,
            DROP COLUMN IF EXISTS pinned_idp_prev_certs_json,
            DROP COLUMN IF EXISTS pinned_idp_certs_json,
            DROP COLUMN IF EXISTS pinned_idp_sso_url,
            DROP COLUMN IF EXISTS pinned_idp_entity_id,
            DROP COLUMN IF EXISTS provider_preset
        """
    )

    op.execute("DROP POLICY IF EXISTS consumed_exchange_tokens_bypass_only ON consumed_exchange_tokens")
    op.execute("DROP TABLE IF EXISTS consumed_exchange_tokens")

    op.execute("DROP POLICY IF EXISTS user_identities_org_isolation ON user_identities")
    op.execute("DROP TABLE IF EXISTS user_identities")
