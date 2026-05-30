"""Initial manifest store schema (workspace, projects, api keys).

Revision ID: 001
Revises:
Create Date: 2026-05-30

"""

from typing import Sequence, Union

from alembic import op

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS workspace_manifest (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            manifest JSONB NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS workspace_nodes (
            id TEXT PRIMARY KEY,
            type TEXT NOT NULL,
            display_name TEXT NOT NULL DEFAULT '',
            parent_id TEXT,
            sort_order INTEGER NOT NULL DEFAULT 0,
            project_id TEXT,
            org_id TEXT,
            default_tags JSONB NOT NULL DEFAULT '{}',
            permissions JSONB NOT NULL DEFAULT '{}'
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_workspace_nodes_parent_id "
        "ON workspace_nodes (parent_id)"
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS metadata_stale_projects (
            project_id TEXT PRIMARY KEY
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS projects (
            project_id TEXT PRIMARY KEY,
            manifest JSONB NOT NULL,
            version INTEGER NOT NULL DEFAULT 1,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS api_keys (
            id BIGSERIAL PRIMARY KEY,
            key_hash TEXT NOT NULL UNIQUE,
            org_scope JSONB NOT NULL,
            label TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS api_keys")
    op.execute("DROP TABLE IF EXISTS projects")
    op.execute("DROP TABLE IF EXISTS metadata_stale_projects")
    op.execute("DROP TABLE IF EXISTS workspace_nodes")
    op.execute("DROP TABLE IF EXISTS workspace_manifest")
