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
    org_scope_wildcard BOOLEAN NOT NULL DEFAULT false,
    label TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ,
    last_used_at TIMESTAMPTZ,
    revoked_at TIMESTAMPTZ,
    rotation_grace_until TIMESTAMPTZ
)
"""

API_KEY_AUDIT_ORG_COLUMN = """
ALTER TABLE api_key_audit_log ADD COLUMN IF NOT EXISTS org_id TEXT REFERENCES organizations(org_id) ON DELETE SET NULL
"""

API_KEY_AUDIT_LOG_TABLE = """
CREATE TABLE IF NOT EXISTS api_key_audit_log (
    id BIGSERIAL PRIMARY KEY,
    key_id BIGINT REFERENCES api_keys(id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    actor_user_id UUID,
    actor_ip TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
)
"""

RATE_LIMIT_BUCKETS_TABLE = """
CREATE TABLE IF NOT EXISTS rate_limit_buckets (
    bucket_key TEXT NOT NULL,
    window_start TIMESTAMPTZ NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (bucket_key, window_start)
)
"""

USERS_TABLE = """
CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    display_name TEXT,
    is_active BOOLEAN NOT NULL DEFAULT true,
    is_platform_admin BOOLEAN NOT NULL DEFAULT false,
    token_version INTEGER NOT NULL DEFAULT 1,
    must_change_password BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
)
"""

USERS_MUST_CHANGE_PASSWORD_COLUMN = """
ALTER TABLE users ADD COLUMN IF NOT EXISTS must_change_password BOOLEAN NOT NULL DEFAULT false
"""

USER_ORG_GRANTS_TABLE = """
CREATE TABLE IF NOT EXISTS user_org_grants (
    user_id UUID REFERENCES users(id) ON DELETE CASCADE,
    org_id TEXT NOT NULL,
    PRIMARY KEY (user_id, org_id)
)
"""

USER_ORG_GRANTS_INDEX = """
CREATE INDEX IF NOT EXISTS idx_user_org_grants_user_id ON user_org_grants (user_id)
"""

REFRESH_TOKENS_TABLE = """
CREATE TABLE IF NOT EXISTS refresh_tokens (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
)
"""

REFRESH_TOKENS_USER_INDEX = """
CREATE INDEX IF NOT EXISTS idx_refresh_tokens_user_id ON refresh_tokens (user_id)
"""

ORGANIZATIONS_TABLE = """
CREATE TABLE IF NOT EXISTS organizations (
    org_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    is_active BOOLEAN NOT NULL DEFAULT true
)
"""

API_KEY_ORGS_TABLE = """
CREATE TABLE IF NOT EXISTS api_key_orgs (
    key_id BIGINT NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
    org_id TEXT NOT NULL REFERENCES organizations(org_id) ON DELETE CASCADE,
    PRIMARY KEY (key_id, org_id)
)
"""

DATA_AUDIT_LOG_TABLE = """
CREATE TABLE IF NOT EXISTS data_audit_log (
    id BIGSERIAL PRIMARY KEY,
    event_time TIMESTAMPTZ NOT NULL DEFAULT now(),
    org_id TEXT NOT NULL REFERENCES organizations(org_id),
    user_id UUID REFERENCES users(id),
    api_key_id BIGINT REFERENCES api_keys(id) ON DELETE SET NULL,
    actor_ip INET,
    action TEXT NOT NULL,
    resource_type TEXT,
    resource_id TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'
)
"""

DATA_AUDIT_LOG_ORG_TIME_INDEX = """
CREATE INDEX IF NOT EXISTS data_audit_log_org_time_idx
ON data_audit_log (org_id, event_time DESC)
"""

DATA_AUDIT_LOG_USER_TIME_INDEX = """
CREATE INDEX IF NOT EXISTS data_audit_log_user_time_idx
ON data_audit_log (user_id, event_time DESC)
"""

ALL_DDL_STATEMENTS: tuple[str, ...] = (
    WORKSPACE_MANIFEST_TABLE,
    WORKSPACE_NODES_TABLE,
    WORKSPACE_NODES_PARENT_INDEX,
    METADATA_STALE_TABLE,
    PROJECTS_TABLE,
    API_KEYS_TABLE,
    API_KEY_AUDIT_LOG_TABLE,
    RATE_LIMIT_BUCKETS_TABLE,
    USERS_TABLE,
    USERS_MUST_CHANGE_PASSWORD_COLUMN,
    USER_ORG_GRANTS_TABLE,
    USER_ORG_GRANTS_INDEX,
    REFRESH_TOKENS_TABLE,
    REFRESH_TOKENS_USER_INDEX,
    ORGANIZATIONS_TABLE,
    API_KEY_ORGS_TABLE,
    DATA_AUDIT_LOG_TABLE,
    DATA_AUDIT_LOG_ORG_TIME_INDEX,
    DATA_AUDIT_LOG_USER_TIME_INDEX,
    API_KEY_AUDIT_ORG_COLUMN,
)
