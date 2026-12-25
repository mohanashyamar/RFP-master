"""Allow catalog rows to stay pending until schema bootstrap succeeds.

Revision ID: 032
Revises: 031
Create Date: 2026-12-23
"""

from __future__ import annotations

from alembic import op

revision: str = "032"
down_revision: str | None = "031"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE vector_db_catalog DROP CONSTRAINT IF EXISTS chk_vector_db_catalog_status")
    op.execute(
        """
        ALTER TABLE vector_db_catalog
        ADD CONSTRAINT chk_vector_db_catalog_status
        CHECK (status IN ('pending', 'active', 'deactivated', 'failed'))
        """
    )


def downgrade() -> None:
    op.execute("UPDATE vector_db_catalog SET status = 'failed' WHERE status = 'pending'")
    op.execute("ALTER TABLE vector_db_catalog DROP CONSTRAINT IF EXISTS chk_vector_db_catalog_status")
    op.execute(
        """
        ALTER TABLE vector_db_catalog
        ADD CONSTRAINT chk_vector_db_catalog_status
        CHECK (status IN ('active', 'deactivated', 'failed'))
        """
    )
