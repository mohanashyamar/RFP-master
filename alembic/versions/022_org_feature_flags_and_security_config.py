"""Per-organization feature flags and security policy.

Revision ID: 022
Revises: 021
Create Date: 2026-06-14
"""

from __future__ import annotations

from typing import Sequence

from alembic import op

revision: str = "022"
down_revision: str | None = "021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS org_feature_flags (
            org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
            retrieval_rescue_enabled BOOLEAN NOT NULL DEFAULT false,
            retrieval_audit_mode TEXT NOT NULL DEFAULT 'auto',
            pii_redaction_enabled BOOLEAN NOT NULL DEFAULT false,
            metadata_enrichment_enabled BOOLEAN NOT NULL DEFAULT false,
            quarantine_suspicious BOOLEAN NOT NULL DEFAULT false,
            mcp_local_inference_required BOOLEAN NOT NULL DEFAULT true,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT chk_org_feature_audit_mode
                CHECK (retrieval_audit_mode IN ('off', 'auto', 'on'))
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS org_security_config (
            org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
            password_min_length INT NOT NULL DEFAULT 8,
            password_require_numbers BOOLEAN NOT NULL DEFAULT false,
            password_require_uppercase BOOLEAN NOT NULL DEFAULT false,
            password_require_special BOOLEAN NOT NULL DEFAULT false,
            password_max_age_days INT,
            mfa_required BOOLEAN NOT NULL DEFAULT false,
            session_timeout_minutes INT NOT NULL DEFAULT 10080,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT chk_org_security_min_length CHECK (password_min_length >= 8 AND password_min_length <= 128),
            CONSTRAINT chk_org_security_max_age CHECK (password_max_age_days IS NULL OR password_max_age_days >= 1),
            CONSTRAINT chk_org_security_session_timeout
                CHECK (session_timeout_minutes >= 5 AND session_timeout_minutes <= 525600)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS org_security_config")
    op.execute("DROP TABLE IF EXISTS org_feature_flags")
