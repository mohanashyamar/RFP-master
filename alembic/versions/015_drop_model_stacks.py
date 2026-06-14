"""Drop legacy model_stacks table if present (removed from 013 — see REMOVE_SEARCH_STACKS).

Revision ID: 015
Revises: 014
Create Date: 2026-06-12

Fresh installs: 013 no longer creates model_stacks; this migration is a no-op.
Legacy DBs that ran an earlier 013 revision: drops the obsolete table and FK guards.
"""

from __future__ import annotations

from typing import Sequence

from alembic import op

revision: str = "015"
down_revision: str | None = "014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DROP TABLE IF EXISTS model_stacks CASCADE")


def downgrade() -> None:
    # Irreversible: model_stacks was dropped in upgrade(); no table to restore.
    pass
