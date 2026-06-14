"""Per-organization document connectors and SSO configuration.

Revision ID: 024
Revises: 023
Create Date: 2026-06-14
"""

from __future__ import annotations

from typing import Sequence

from alembic import op

revision: str = "024"
down_revision: str | None = "023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS org_connector_catalog (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id TEXT NOT NULL REFERENCES organizations(org_id) ON DELETE CASCADE,
            connector_type TEXT NOT NULL,
            display_name TEXT NOT NULL,
            config JSONB NOT NULL DEFAULT '{}',
            credentials_enc TEXT,
            enabled BOOLEAN NOT NULL DEFAULT true,
            last_synced_at TIMESTAMPTZ,
            error_message TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT chk_org_connector_type
                CHECK (connector_type IN ('local_folder', 's3'))
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_org_connector_catalog_org
            ON org_connector_catalog (org_id, updated_at DESC)
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS org_sso_config (
            org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
            provider TEXT NOT NULL DEFAULT 'oidc',
            discovery_url TEXT,
            client_id TEXT,
            client_secret_enc TEXT,
            saml_metadata_url TEXT,
            saml_entity_id TEXT,
            enabled BOOLEAN NOT NULL DEFAULT false,
            force_sso BOOLEAN NOT NULL DEFAULT false,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT chk_org_sso_provider CHECK (provider IN ('oidc', 'saml'))
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS org_sso_config")
    op.execute("DROP TABLE IF EXISTS org_connector_catalog")
