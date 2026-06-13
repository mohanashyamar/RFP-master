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
    role TEXT NOT NULL DEFAULT 'member',
    PRIMARY KEY (user_id, org_id),
    CONSTRAINT chk_user_org_grants_role CHECK (role IN ('member', 'org_admin'))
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
    role TEXT NOT NULL DEFAULT 'member',
    PRIMARY KEY (key_id, org_id),
    CONSTRAINT chk_api_key_orgs_role CHECK (role IN ('member', 'readonly'))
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

INGEST_DOCUMENTS_TABLE = """
CREATE TABLE IF NOT EXISTS ingest_documents (
    document_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    source_key TEXT NOT NULL,
    doc_hash TEXT NOT NULL,
    ingested_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at TIMESTAMPTZ
)
"""

INGEST_DOCUMENTS_ACTIVE_SOURCE_INDEX = """
CREATE UNIQUE INDEX IF NOT EXISTS ingest_documents_active_source_idx
ON ingest_documents (org_id, project_id, source_key)
WHERE deleted_at IS NULL
"""

INGEST_DOCUMENTS_ACTIVE_DOC_HASH_INDEX = """
CREATE UNIQUE INDEX IF NOT EXISTS ingest_documents_active_doc_hash_idx
ON ingest_documents (org_id, project_id, doc_hash)
WHERE deleted_at IS NULL
"""

INGEST_DOCUMENTS_ORG_PROJECT_INDEX = """
CREATE INDEX IF NOT EXISTS ingest_documents_org_project_idx
ON ingest_documents (org_id, project_id)
WHERE deleted_at IS NULL
"""

MODEL_CATALOG_TYPES = """
DO $$
BEGIN
    CREATE TYPE model_class AS ENUM (
        'offline_embedding',
        'offline_reranking',
        'offline_llm',
        'online_llm'
    );
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$
"""

MODEL_STATUS_TYPE = """
DO $$
BEGIN
    CREATE TYPE model_status AS ENUM (
        'pending',
        'downloading',
        'active',
        'failed',
        'deactivated'
    );
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$
"""

MODEL_CATALOG_TABLE = """
CREATE TABLE IF NOT EXISTS model_catalog (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id TEXT REFERENCES organizations(org_id) ON DELETE CASCADE,
    repo_id TEXT NOT NULL,
    display_name TEXT NOT NULL,
    model_class model_class NOT NULL,
    status model_status NOT NULL DEFAULT 'pending',
    download_pct SMALLINT NOT NULL DEFAULT 0,
    error_message TEXT,
    local_dir TEXT,
    base_url TEXT,
    api_key_enc TEXT,
    provider_tag TEXT,
    embedding_dim INT,
    max_tokens INT,
    query_style TEXT DEFAULT 'plain',
    embedding_family TEXT,
    tags JSONB NOT NULL DEFAULT '[]'::jsonb,
    hf_downloads INT,
    hf_likes INT,
    cloud_inference_provider TEXT,
    cloud_model_id TEXT,
    compatible_rerankers JSONB NOT NULL DEFAULT '[]'::jsonb,
    endpoint TEXT,
    recommended_chunk_tokens INT,
    recommended_overlap_tokens INT,
    rerank_passage_tokens INT,
    min_recommended_ram_gb DOUBLE PRECISION,
    block_on_insufficient_hardware BOOLEAN NOT NULL DEFAULT false,
    tier TEXT NOT NULL DEFAULT 'curated',
    provider TEXT NOT NULL DEFAULT 'local',
    role TEXT NOT NULL DEFAULT 'embedding',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    activated_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""

MODEL_CATALOG_ORG_REPO_CLASS_INDEX = """
CREATE UNIQUE INDEX IF NOT EXISTS uq_model_catalog_org_repo_class
ON model_catalog (COALESCE(org_id, ''), repo_id, model_class)
"""

MODEL_CATALOG_STATUS_CLASS_INDEX = """
CREATE INDEX IF NOT EXISTS ix_model_catalog_status_class
ON model_catalog (status, model_class)
"""

MODEL_CATALOG_ORG_STATUS_CLASS_INDEX = """
CREATE INDEX IF NOT EXISTS ix_model_catalog_org_status_class
ON model_catalog (org_id, status, model_class)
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
    INGEST_DOCUMENTS_TABLE,
    INGEST_DOCUMENTS_ACTIVE_SOURCE_INDEX,
    INGEST_DOCUMENTS_ACTIVE_DOC_HASH_INDEX,
    INGEST_DOCUMENTS_ORG_PROJECT_INDEX,
    MODEL_CATALOG_TYPES,
    MODEL_STATUS_TYPE,
    MODEL_CATALOG_TABLE,
    MODEL_CATALOG_ORG_REPO_CLASS_INDEX,
    MODEL_CATALOG_STATUS_CLASS_INDEX,
    MODEL_CATALOG_ORG_STATUS_CLASS_INDEX,
)
