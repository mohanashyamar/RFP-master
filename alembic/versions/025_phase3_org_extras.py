"""Phase 3 org extras: BM25, telemetry, custom roles, audit retention.

Revision ID: 025
Revises: 024
Create Date: 2026-06-14
"""

from __future__ import annotations

from typing import Sequence

from alembic import op

revision: str = "025"
down_revision: str | None = "024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE organizations
        ADD COLUMN IF NOT EXISTS audit_retention_days INT,
        ADD CONSTRAINT chk_org_audit_retention_days
            CHECK (audit_retention_days IS NULL OR audit_retention_days >= 1)
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS org_bm25_config (
            org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
            storage_backend TEXT,
            bucket_name TEXT,
            prefix TEXT,
            endpoint_url TEXT,
            credentials_enc TEXT,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT chk_org_bm25_backend
                CHECK (storage_backend IS NULL OR storage_backend IN ('local', 's3'))
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS org_telemetry_config (
            org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
            enabled BOOLEAN NOT NULL DEFAULT false,
            otlp_endpoint TEXT,
            service_name TEXT,
            headers_enc TEXT,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS org_custom_roles (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            org_id TEXT NOT NULL REFERENCES organizations(org_id) ON DELETE CASCADE,
            role_key TEXT NOT NULL,
            display_name TEXT NOT NULL,
            permissions JSONB NOT NULL DEFAULT '[]',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_org_custom_roles_key UNIQUE (org_id, role_key)
        )
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_org_custom_roles_org
            ON org_custom_roles (org_id, role_key)
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS org_custom_roles")
    op.execute("DROP TABLE IF EXISTS org_telemetry_config")
    op.execute("DROP TABLE IF EXISTS org_bm25_config")
    op.execute(
        """
        ALTER TABLE organizations
        DROP CONSTRAINT IF EXISTS chk_org_audit_retention_days,
        DROP COLUMN IF EXISTS audit_retention_days
        """
    )
