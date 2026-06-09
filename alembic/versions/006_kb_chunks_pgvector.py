"""kb_chunks removed from management DB — data plane uses PGVECTOR_DSN.

Revision ID: 006
Revises: 005
Create Date: 2026-06-09

Vector DDL lives in alembic_vector/ (run via run_pgvector_alembic_upgrade).
This revision is retained so existing management DB heads stay compatible.
"""

from typing import Sequence, Union

revision: str = "006"
down_revision: Union[str, None] = "005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
