"""Add chk_org_id_not_empty constraint on model_catalog.

Revision ID: 018
Revises: 017
Create Date: 2026-06-14

"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "018"
down_revision: Union[str, None] = "017"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE model_catalog
        DROP CONSTRAINT IF EXISTS chk_model_catalog_org_id_not_empty
        """
    )
    op.execute(
        """
        ALTER TABLE model_catalog
        ADD CONSTRAINT chk_model_catalog_org_id_not_empty
        CHECK (org_id IS NULL OR org_id <> '')
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE model_catalog
        DROP CONSTRAINT IF EXISTS chk_model_catalog_org_id_not_empty
        """
    )
