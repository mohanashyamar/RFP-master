"""HNSW vector index and (collection, org_id) composite index on kb_chunks.

Revision ID: 003
Revises: 002
Create Date: 2026-06-13

"""

from typing import Sequence, Union

from alembic import op

revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ORG_POLICY = """
    current_setting('app.current_org_id', true) <> ''
    AND org_id = current_setting('app.current_org_id', true)
"""


def upgrade() -> None:
    op.execute("DELETE FROM kb_chunks WHERE org_id = '' OR org_id IS NULL")
    op.execute(
        """
        ALTER TABLE kb_chunks
        ADD CONSTRAINT kb_chunks_org_id_nonempty CHECK (org_id <> '')
        """
    )
    op.execute("ALTER TABLE kb_chunks ALTER COLUMN org_id DROP DEFAULT")
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public' AND table_name = 'organizations'
            ) THEN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint
                    WHERE conname = 'kb_chunks_org_id_fk'
                ) THEN
                    ALTER TABLE kb_chunks
                    ADD CONSTRAINT kb_chunks_org_id_fk
                    FOREIGN KEY (org_id) REFERENCES organizations(org_id) ON DELETE RESTRICT;
                END IF;
            END IF;
        END $$
        """
    )
    op.execute("ALTER TABLE kb_chunks ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE kb_chunks FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS kb_chunks_org_isolation ON kb_chunks")
    op.execute(
        f"""
        CREATE POLICY kb_chunks_org_isolation ON kb_chunks
        FOR ALL
        USING ({_ORG_POLICY})
        WITH CHECK ({_ORG_POLICY})
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'smartd_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON kb_chunks TO smartd_app, smartd_admin;
            END IF;
        END $$
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS kb_chunks_org_isolation ON kb_chunks")
    op.execute("ALTER TABLE kb_chunks NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE kb_chunks DISABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE kb_chunks DROP CONSTRAINT IF EXISTS kb_chunks_org_id_fk")
    op.execute("ALTER TABLE kb_chunks DROP CONSTRAINT IF EXISTS kb_chunks_org_id_nonempty")
    op.execute("ALTER TABLE kb_chunks ALTER COLUMN org_id SET DEFAULT ''")
