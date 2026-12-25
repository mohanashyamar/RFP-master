"""Server-side SSO login attempts and SAML assertion replay records.

Revision ID: 033
Revises: 032
Create Date: 2026-12-24
"""

from __future__ import annotations

from alembic import op

revision: str = "033"
down_revision: str | None = "032"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS sso_login_attempts (
            state_hash TEXT PRIMARY KEY,
            org_id TEXT NOT NULL,
            provider TEXT NOT NULL,
            nonce TEXT NOT NULL,
            code_verifier_enc TEXT,
            saml_request_id TEXT,
            expires_at TIMESTAMPTZ NOT NULL,
            consumed_at TIMESTAMPTZ,
            CONSTRAINT chk_sso_login_attempts_provider CHECK (provider IN ('oidc', 'saml'))
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_sso_login_attempts_expires
            ON sso_login_attempts (expires_at)
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS saml_seen_assertions (
            assertion_id TEXT PRIMARY KEY,
            org_id TEXT NOT NULL,
            expires_at TIMESTAMPTZ NOT NULL
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_saml_seen_assertions_expires
            ON saml_seen_assertions (expires_at)
        """
    )
    for table in ("sso_login_attempts", "saml_seen_assertions"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS saml_seen_assertions")
    op.execute("DROP TABLE IF EXISTS sso_login_attempts")
