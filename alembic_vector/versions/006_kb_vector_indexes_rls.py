"""RLS on kb_vector_indexes registry table.

Revision ID: 006
Revises: 005
Create Date: 2026-06-13

"""

from typing import Sequence, Union

from alembic import op

revision: str = "006"
down_revision: Union[str, None] = "005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_ORG_POLICY = """
    current_setting('app.current_org_id', true) <> ''
    AND org_id = current_setting('app.current_org_id', true)
"""


def upgrade() -> None:
    op.execute("ALTER TABLE kb_vector_indexes ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE kb_vector_indexes FORCE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS kb_vector_indexes_org_isolation ON kb_vector_indexes")
    op.execute(
        f"""
        CREATE POLICY kb_vector_indexes_org_isolation ON kb_vector_indexes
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
                GRANT SELECT, INSERT, UPDATE, DELETE ON kb_vector_indexes TO smartd_app, smartd_admin;
            END IF;
        END $$
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS kb_vector_indexes_org_isolation ON kb_vector_indexes")
    op.execute("ALTER TABLE kb_vector_indexes NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE kb_vector_indexes DISABLE ROW LEVEL SECURITY")
