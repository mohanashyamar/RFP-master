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
    rotation_grace_until TIMESTAMPTZ,
    user_id UUID REFERENCES users(id) ON DELETE SET NULL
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
    password_changed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
)
"""

USERS_PASSWORD_CHANGED_AT_COLUMN = """
ALTER TABLE users ADD COLUMN IF NOT EXISTS password_changed_at TIMESTAMPTZ NOT NULL DEFAULT now()
"""

USER_MFA_TOTP_TABLE = """
CREATE TABLE IF NOT EXISTS user_mfa_totp (
    user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    secret_enc TEXT NOT NULL,
    verified BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    verified_at TIMESTAMPTZ
)
"""

USERS_MUST_CHANGE_PASSWORD_COLUMN = """
ALTER TABLE users ADD COLUMN IF NOT EXISTS must_change_password BOOLEAN NOT NULL DEFAULT false
"""

USERS_EMAIL_VERIFIED_COLUMN = """
ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified BOOLEAN NOT NULL DEFAULT true
"""

USERS_EMAIL_VERIFIED_AT_COLUMN = """
ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified_at TIMESTAMPTZ
"""

USERS_TERMS_ACCEPTED_AT_COLUMN = """
ALTER TABLE users ADD COLUMN IF NOT EXISTS terms_accepted_at TIMESTAMPTZ
"""

USERS_TERMS_VERSION_COLUMN = """
ALTER TABLE users ADD COLUMN IF NOT EXISTS terms_version TEXT
"""

SOCIAL_PENDING_ACTIONS_TABLE = """
CREATE TABLE IF NOT EXISTS social_pending_actions (
    token_hash TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    provider TEXT NOT NULL,
    subject TEXT NOT NULL,
    email TEXT,
    display_name TEXT,
    target_user_id UUID REFERENCES users(id) ON DELETE CASCADE,
    invite_id UUID,
    return_to TEXT,
    expires_at TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""

SOCIAL_PENDING_ACTIONS_INTENT_COLUMN = """
ALTER TABLE social_pending_actions ADD COLUMN IF NOT EXISTS intent TEXT NOT NULL DEFAULT 'login'
"""

SOCIAL_PENDING_ACTIONS_TERMS_VERSION_COLUMN = """
ALTER TABLE social_pending_actions ADD COLUMN IF NOT EXISTS terms_version TEXT
"""

SOCIAL_PENDING_ACTIONS_INDEX = """
CREATE INDEX IF NOT EXISTS idx_social_pending_actions_expires_at
    ON social_pending_actions (expires_at)
"""

AUTH_EMAIL_CODES_TABLE = """
CREATE TABLE IF NOT EXISTS auth_email_codes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT NOT NULL,
    purpose TEXT NOT NULL,
    code_salt TEXT NOT NULL,
    code_hash TEXT NOT NULL,
    user_id UUID REFERENCES users(id) ON DELETE CASCADE,
    payload_json TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 5,
    expires_at TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""

AUTH_EMAIL_CODES_INDEX = """
CREATE INDEX IF NOT EXISTS idx_auth_email_codes_email_purpose_created
    ON auth_email_codes (email, purpose, created_at DESC)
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

ORG_INGEST_CONFIG_TABLE = """
CREATE TABLE IF NOT EXISTS org_ingest_config (
    org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
    chunk_quota BIGINT,
    max_file_bytes BIGINT,
    max_section_bytes BIGINT,
    max_concurrent_jobs INT,
    max_files_per_start INT,
    max_staged_bytes BIGINT,
    allowed_extensions JSONB,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_org_ingest_chunk_quota CHECK (chunk_quota IS NULL OR chunk_quota >= 0),
    CONSTRAINT chk_org_ingest_max_file CHECK (max_file_bytes IS NULL OR max_file_bytes >= 1024),
    CONSTRAINT chk_org_ingest_max_section CHECK (max_section_bytes IS NULL OR max_section_bytes >= 1024),
    CONSTRAINT chk_org_ingest_concurrent CHECK (max_concurrent_jobs IS NULL OR max_concurrent_jobs >= 1),
    CONSTRAINT chk_org_ingest_max_files CHECK (max_files_per_start IS NULL OR max_files_per_start >= 1),
    CONSTRAINT chk_org_ingest_max_staged CHECK (max_staged_bytes IS NULL OR max_staged_bytes >= 1)
)
"""

ORG_WEBHOOK_CONFIG_TABLE = """
CREATE TABLE IF NOT EXISTS org_webhook_config (
    org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
    webhook_url TEXT,
    webhook_secret_enc TEXT,
    timeout_seconds INT NOT NULL DEFAULT 10,
    max_attempts INT NOT NULL DEFAULT 3,
    backoff_seconds JSONB NOT NULL DEFAULT '[5, 30, 120]',
    enabled BOOLEAN NOT NULL DEFAULT true,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_org_webhook_timeout CHECK (timeout_seconds >= 1 AND timeout_seconds <= 300),
    CONSTRAINT chk_org_webhook_max_attempts CHECK (max_attempts >= 1 AND max_attempts <= 20)
)
"""

ORG_RATE_LIMIT_CONFIG_TABLE = """
CREATE TABLE IF NOT EXISTS org_rate_limit_config (
    org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
    general_per_minute INT NOT NULL DEFAULT 120,
    login_per_minute INT NOT NULL DEFAULT 10,
    ingest_start_per_minute INT NOT NULL DEFAULT 10,
    ingest_org_start_per_minute INT NOT NULL DEFAULT 30,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_org_rate_limit_general CHECK (general_per_minute >= 1),
    CONSTRAINT chk_org_rate_limit_login CHECK (login_per_minute >= 1),
    CONSTRAINT chk_org_rate_limit_ingest_start CHECK (ingest_start_per_minute >= 1),
    CONSTRAINT chk_org_rate_limit_ingest_org CHECK (ingest_org_start_per_minute >= 1)
)
"""

ORG_FEATURE_FLAGS_TABLE = """
CREATE TABLE IF NOT EXISTS org_feature_flags (
    org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
    retrieval_rescue_enabled BOOLEAN NOT NULL DEFAULT false,
    retrieval_audit_mode TEXT NOT NULL DEFAULT 'auto',
    pii_redaction_enabled BOOLEAN NOT NULL DEFAULT false,
    metadata_enrichment_enabled BOOLEAN NOT NULL DEFAULT false,
    quarantine_suspicious BOOLEAN NOT NULL DEFAULT false,
    mcp_local_inference_required BOOLEAN NOT NULL DEFAULT true,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_org_feature_audit_mode
        CHECK (retrieval_audit_mode IN ('off', 'auto', 'on'))
)
"""

ORG_SECURITY_CONFIG_TABLE = """
CREATE TABLE IF NOT EXISTS org_security_config (
    org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
    password_min_length INT NOT NULL DEFAULT 8,
    password_require_numbers BOOLEAN NOT NULL DEFAULT false,
    password_require_uppercase BOOLEAN NOT NULL DEFAULT false,
    password_require_special BOOLEAN NOT NULL DEFAULT false,
    password_max_age_days INT,
    mfa_required BOOLEAN NOT NULL DEFAULT false,
    session_timeout_minutes INT NOT NULL DEFAULT 10080,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_org_security_min_length CHECK (password_min_length >= 8 AND password_min_length <= 128),
    CONSTRAINT chk_org_security_max_age CHECK (password_max_age_days IS NULL OR password_max_age_days >= 1),
    CONSTRAINT chk_org_security_session_timeout
        CHECK (session_timeout_minutes >= 5 AND session_timeout_minutes <= 525600)
)
"""

ORG_CONNECTOR_CATALOG_TABLE = """
CREATE TABLE IF NOT EXISTS org_connector_catalog (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id TEXT NOT NULL REFERENCES organizations(org_id) ON DELETE CASCADE,
    connector_type TEXT NOT NULL,
    display_name TEXT NOT NULL,
    config JSONB NOT NULL DEFAULT '{}',
    credentials_enc TEXT,
    enabled BOOLEAN NOT NULL DEFAULT true,
    last_synced_at TIMESTAMPTZ,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_org_connector_type
        CHECK (connector_type IN ('local_folder', 's3'))
)
"""

ORG_CONNECTOR_CATALOG_INDEX = """
CREATE INDEX IF NOT EXISTS idx_org_connector_catalog_org
    ON org_connector_catalog (org_id, updated_at DESC)
"""

ORG_SSO_CONFIG_TABLE = """
CREATE TABLE IF NOT EXISTS org_sso_config (
    org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
    provider TEXT NOT NULL DEFAULT 'oidc',
    discovery_url TEXT,
    client_id TEXT,
    client_secret_enc TEXT,
    saml_metadata_url TEXT,
    saml_entity_id TEXT,
    enabled BOOLEAN NOT NULL DEFAULT false,
    force_sso BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_org_sso_provider CHECK (provider IN ('oidc', 'saml'))
)
"""

ORGANIZATIONS_AUDIT_RETENTION_COLUMN = """
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS audit_retention_days INT
"""

ORG_BM25_CONFIG_TABLE = """
CREATE TABLE IF NOT EXISTS org_bm25_config (
    org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
    storage_backend TEXT,
    bucket_name TEXT,
    prefix TEXT,
    endpoint_url TEXT,
    credentials_enc TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_org_bm25_backend
        CHECK (storage_backend IS NULL OR storage_backend IN ('local', 's3'))
)
"""

ORG_TELEMETRY_CONFIG_TABLE = """
CREATE TABLE IF NOT EXISTS org_telemetry_config (
    org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
    enabled BOOLEAN NOT NULL DEFAULT false,
    otlp_endpoint TEXT,
    service_name TEXT,
    headers_enc TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""

ORG_CUSTOM_ROLES_TABLE = """
CREATE TABLE IF NOT EXISTS org_custom_roles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id TEXT NOT NULL REFERENCES organizations(org_id) ON DELETE CASCADE,
    role_key TEXT NOT NULL,
    display_name TEXT NOT NULL,
    permissions JSONB NOT NULL DEFAULT '[]',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_org_custom_roles_key UNIQUE (org_id, role_key)
)
"""

ORG_CUSTOM_ROLES_INDEX = """
CREATE INDEX IF NOT EXISTS idx_org_custom_roles_org
    ON org_custom_roles (org_id, role_key)
"""

ORG_RETRIEVAL_CONFIG_TABLE = """
CREATE TABLE IF NOT EXISTS org_retrieval_config (
    org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
    values JSONB NOT NULL DEFAULT '{}',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""

ORG_PROMPT_CONFIG_TABLE = """
CREATE TABLE IF NOT EXISTS org_prompt_config (
    org_id TEXT PRIMARY KEY REFERENCES organizations(org_id) ON DELETE CASCADE,
    answer_system TEXT NOT NULL DEFAULT '',
    user_template TEXT NOT NULL DEFAULT '',
    mcp_instructions TEXT NOT NULL DEFAULT '',
    rerank_instruction TEXT NOT NULL DEFAULT '',
    context_profile TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_org_rerank_length CHECK (char_length(rerank_instruction) <= 500)
)
"""

ORG_COLLECTION_PROMPTS_TABLE = """
CREATE TABLE IF NOT EXISTS org_collection_prompts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id TEXT NOT NULL REFERENCES organizations(org_id) ON DELETE CASCADE,
    corpus_type TEXT NOT NULL,
    label TEXT NOT NULL,
    preamble TEXT NOT NULL DEFAULT '',
    rerank_instruction TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_org_collection_corpus UNIQUE (org_id, corpus_type),
    CONSTRAINT chk_preamble_length CHECK (char_length(preamble) <= 2000),
    CONSTRAINT chk_rerank_length CHECK (char_length(rerank_instruction) <= 500)
)
"""

ORG_COLLECTION_PROMPTS_INDEX = """
CREATE INDEX IF NOT EXISTS idx_org_collection_prompts_org
    ON org_collection_prompts (org_id)
"""

USERS_DELETED_AT_COLUMN = """
ALTER TABLE users ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ
"""

USER_PASSKEYS_TABLE = """
CREATE TABLE IF NOT EXISTS user_passkeys (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    credential_id TEXT NOT NULL UNIQUE,
    public_key TEXT NOT NULL,
    sign_count BIGINT NOT NULL DEFAULT 0,
    transports_json TEXT NOT NULL DEFAULT '[]',
    name TEXT NOT NULL DEFAULT 'Passkey',
    aaguid TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_used_at TIMESTAMPTZ
)
"""

USER_PASSKEYS_USER_INDEX = """
CREATE INDEX IF NOT EXISTS idx_user_passkeys_user_id
    ON user_passkeys (user_id)
"""

WEBAUTHN_CHALLENGES_TABLE = """
CREATE TABLE IF NOT EXISTS webauthn_challenges (
    challenge_hash TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    user_id UUID REFERENCES users(id) ON DELETE CASCADE,
    email TEXT,
    expires_at TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""

WEBAUTHN_CHALLENGES_EXPIRES_INDEX = """
CREATE INDEX IF NOT EXISTS idx_webauthn_challenges_expires_at
    ON webauthn_challenges (expires_at)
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
    USERS_PASSWORD_CHANGED_AT_COLUMN,
    USERS_EMAIL_VERIFIED_COLUMN,
    USERS_EMAIL_VERIFIED_AT_COLUMN,
    USERS_TERMS_ACCEPTED_AT_COLUMN,
    USERS_TERMS_VERSION_COLUMN,
    USERS_DELETED_AT_COLUMN,
    USER_PASSKEYS_TABLE,
    USER_PASSKEYS_USER_INDEX,
    WEBAUTHN_CHALLENGES_TABLE,
    WEBAUTHN_CHALLENGES_EXPIRES_INDEX,
    SOCIAL_PENDING_ACTIONS_TABLE,
    SOCIAL_PENDING_ACTIONS_INTENT_COLUMN,
    SOCIAL_PENDING_ACTIONS_TERMS_VERSION_COLUMN,
    SOCIAL_PENDING_ACTIONS_INDEX,
    AUTH_EMAIL_CODES_TABLE,
    AUTH_EMAIL_CODES_INDEX,
    USER_MFA_TOTP_TABLE,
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
    ORG_RATE_LIMIT_CONFIG_TABLE,
    ORG_INGEST_CONFIG_TABLE,
    ORG_WEBHOOK_CONFIG_TABLE,
    ORG_FEATURE_FLAGS_TABLE,
    ORG_SECURITY_CONFIG_TABLE,
    ORG_CONNECTOR_CATALOG_TABLE,
    ORG_CONNECTOR_CATALOG_INDEX,
    ORG_SSO_CONFIG_TABLE,
    ORGANIZATIONS_AUDIT_RETENTION_COLUMN,
    ORG_BM25_CONFIG_TABLE,
    ORG_TELEMETRY_CONFIG_TABLE,
    ORG_CUSTOM_ROLES_TABLE,
    ORG_CUSTOM_ROLES_INDEX,
    ORG_RETRIEVAL_CONFIG_TABLE,
    ORG_PROMPT_CONFIG_TABLE,
    ORG_COLLECTION_PROMPTS_TABLE,
    ORG_COLLECTION_PROMPTS_INDEX,
)
