"""Composite primary key (org_id, chunk_id) on kb_chunks.

Revision ID: 005
Revises: 004
Create Date: 2026-06-13

"""

from typing import Sequence, Union

from alembic import op

revision: str = "005"
down_revision: Union[str, None] = "004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        DELETE FROM kb_chunks a
        USING kb_chunks b
        WHERE a.ctid < b.ctid
          AND a.org_id = b.org_id
          AND a.chunk_id = b.chunk_id
        """
    )
    op.execute("ALTER TABLE kb_chunks DROP CONSTRAINT IF EXISTS kb_chunks_pkey")
    op.execute(
        "ALTER TABLE kb_chunks ADD CONSTRAINT kb_chunks_pkey PRIMARY KEY (org_id, chunk_id)"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE kb_chunks DROP CONSTRAINT IF EXISTS kb_chunks_pkey")
    op.execute("ALTER TABLE kb_chunks ADD CONSTRAINT kb_chunks_pkey PRIMARY KEY (chunk_id)")
