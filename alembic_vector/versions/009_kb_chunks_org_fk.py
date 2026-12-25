"""Add the kb_chunks organization foreign key once organizations exists.

Revision ID: 009
Revises: 008
Create Date: 2026-12-23
"""

from collections.abc import Sequence

from alembic import op

revision: str = "009"
down_revision: str | None = "008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public' AND table_name = 'organizations'
            ) AND EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public' AND table_name = 'kb_chunks'
            ) AND NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'kb_chunks_org_id_fk'
            ) THEN
                ALTER TABLE kb_chunks
                ADD CONSTRAINT kb_chunks_org_id_fk
                FOREIGN KEY (org_id) REFERENCES organizations(org_id) ON DELETE RESTRICT
                NOT VALID;
                IF NOT EXISTS (
                    SELECT 1
                    FROM kb_chunks c
                    WHERE NOT EXISTS (
                        SELECT 1 FROM organizations o WHERE o.org_id = c.org_id
                    )
                ) THEN
                    ALTER TABLE kb_chunks VALIDATE CONSTRAINT kb_chunks_org_id_fk;
                END IF;
            END IF;
        END $$
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE kb_chunks DROP CONSTRAINT IF EXISTS kb_chunks_org_id_fk")
