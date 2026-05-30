"""DDL for Postgres manifest store (applied via Alembic; also used for legacy bootstrap)."""

WORKSPACE_MANIFEST_TABLE = """
CREATE TABLE IF NOT EXISTS workspace_manifest (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    manifest JSONB NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
)
"""

WORKSPACE_NODES_TABLE = """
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

WORKSPACE_NODES_PARENT_INDEX = """
CREATE INDEX IF NOT EXISTS idx_workspace_nodes_parent_id ON workspace_nodes (parent_id)
"""

METADATA_STALE_TABLE = """
CREATE TABLE IF NOT EXISTS metadata_stale_projects (
    project_id TEXT PRIMARY KEY
)
"""

PROJECTS_TABLE = """
CREATE TABLE IF NOT EXISTS projects (
    project_id TEXT PRIMARY KEY,
    manifest JSONB NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
)
"""

API_KEYS_TABLE = """
CREATE TABLE IF NOT EXISTS api_keys (
    id BIGSERIAL PRIMARY KEY,
    key_hash TEXT NOT NULL UNIQUE,
    org_scope JSONB NOT NULL,
    label TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
)
"""

ALL_DDL_STATEMENTS: tuple[str, ...] = (
    WORKSPACE_MANIFEST_TABLE,
    WORKSPACE_NODES_TABLE,
    WORKSPACE_NODES_PARENT_INDEX,
    METADATA_STALE_TABLE,
    PROJECTS_TABLE,
    API_KEYS_TABLE,
)
