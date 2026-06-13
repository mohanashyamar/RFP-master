"""Add org_id to model_catalog for per-org cloud inference credentials.

Revision ID: 017
Revises: 016
Create Date: 2026-06-14

"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "017"
down_revision: Union[str, None] = "016"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE model_catalog
        ADD COLUMN IF NOT EXISTS org_id TEXT REFERENCES organizations(org_id) ON DELETE CASCADE
        """
    )
    op.execute("DROP INDEX IF EXISTS uq_model_catalog_repo_class")
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_model_catalog_org_repo_class
        ON model_catalog (COALESCE(org_id, ''), repo_id, model_class)
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_model_catalog_org_status_class
        ON model_catalog (org_id, status, model_class)
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_model_catalog_org_status_class")
    op.execute("DROP INDEX IF EXISTS uq_model_catalog_org_repo_class")
    op.execute("ALTER TABLE model_catalog DROP COLUMN IF EXISTS org_id")
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_model_catalog_repo_class
        ON model_catalog (repo_id, model_class)
        """
    )
