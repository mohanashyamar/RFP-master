# Multi-Tenant UI Abstraction Opportunities

> **Purpose:** Deep analysis of every system in the codebase that is currently
> hardcoded or env-var-driven but could be made UI-driven and org-configurable,
> following the model catalog / vector DB catalog abstraction pattern already
> established in this codebase.
>
> **Date:** 2026-06-14  
> **Pattern Reference:** Model catalog (`model_catalog_*`) and Vector DB catalog
> (`vector_db_catalog_*`) are the gold standard to mirror.

---

## How to Read This Document

Each section covers one system. For each:
- **Current state** — how it is wired today (hardcoded / env var / DB)
- **Gap** — what is missing for true org-level control
- **Abstraction** — what the catalog/table/UI would look like
- **Priority** — P1 (blocking for SaaS), P2 (important), P3 (nice-to-have)

---

## System Map: Current Abstraction State

```
✅ FULLY ABSTRACTED (DB-backed, org-scoped, API + UI)
   • Cloud embedding/reranking/LLM credentials (model_catalog + OrgCloudInferencePanel)
   • Vector database selection (vector_db_catalog + OrgVectorDbPanel)
   • Per-org rate limits (org_rate_limit_config + OrgRateLimitPanel)
   • Org self-service API keys (org_api_keys + OrgApiKeysPanel)
   • Ingest quotas & file limits (org_ingest_config + OrgIngestConfigPanel)
   • Webhook delivery (org_webhook_config + OrgWebhookPanel)
   • SSO OIDC + SAML (org_sso_config + OrgSsoPanel + auth_sso routes)
   • Password / security policy (org_security_config + OrgSecurityPanel)
   • Feature flags (org_feature_flags + AdminOrgFeaturesPanel)
   • Document connectors (org_connector_catalog + OrgConnectorsPanel)
   • BM25 object storage (org_bm25_config + AdminOrgStoragePanel)
   • OTLP telemetry (org_telemetry_config + OrgTelemetryPanel)
   • Custom RBAC roles (org_custom_roles + OrgRolesPanel)
   • Audit log retention (organizations.audit_retention_days + OrgAuditRetentionPanel)
   • Per-org retrieval tuning (org_retrieval_config + OrgRetrievalConfigPanel)

⚠️  PARTIALLY ABSTRACTED
   • Org secrets sidecar — filesystem orgs/{org_id}/.env deprecated; cloud keys in catalog

❌ NOT ABSTRACTED (intentionally global or not built)
   • Notifications / alerting — no system exists
   • Model-server fleet URLs — platform env
   • JWT secret, main Postgres URL, Redis, CORS, bootstrap creds
```

---

## P1 — Blocking for Production SaaS

### 1. Rate Limiting — Per-Org Tiers

**Current state:**
All limits are global env vars. No org can have different limits.

```
RATE_LIMIT_PER_MINUTE          = 120   (global)
AUTH_LOGIN_RATE_LIMIT_PER_MINUTE = 10  (global)
INGEST_START_RATE_LIMIT_PER_MINUTE = 10 (global)
INGEST_ORG_START_RATE_PER_MINUTE = 30  (global)
```
Files: `src/local_rag/security/rate_limit/policy.py:36-90`

**Gap:** A starter org and an enterprise org hit the same limits. No way to give enterprise orgs higher throughput without touching env vars.

**Abstraction — `org_rate_limit_config` table:**
```sql
CREATE TABLE org_rate_limit_config (
    org_id                    TEXT PRIMARY KEY REFERENCES organizations(org_id),
    general_per_minute        INT DEFAULT 120,
    login_per_minute          INT DEFAULT 10,
    ingest_start_per_minute   INT DEFAULT 10,
    ingest_org_start_per_minute INT DEFAULT 30,
    updated_at                TIMESTAMPTZ DEFAULT now()
);
```
Resolution: `policy.py` checks this table first (via `get_active_org_id()`), falls back to global env.
Maps all four `RateLimitPolicyKind` values in code (`GENERAL`, `AUTH_LOGIN`, `INGEST_START`, `INGEST_ORG_START`).

**UI:** Org admin settings card — "API Rate Limits" with four number inputs.  
**Admin UI:** Platform admin sets tier presets (starter/growth/enterprise), assigns per org.

**Routes:**
```
GET/PATCH /api/organizations/{org_id}/rate-limits
GET/PATCH /api/admin/organizations/{org_id}/rate-limits
```

---

### 2. API Key Management — Org Self-Service

**Current state:**
Only platform admins can create API keys (`POST /api/admin/keys`). Orgs cannot create their own keys. Roles are hardcoded: `member` / `readonly` (DB supports both; admin create defaults to `member`).

Files: `api/routes/admin_keys.py`, `src/local_rag/security/org_roles.py:9-11`

**Gap:** Orgs must contact platform admin to get a new API key. This does not scale.

**Abstraction:** Allow org admins to create API keys scoped to their org:
- Key is automatically scoped to their org_id (cannot escalate to other orgs)
- Role choice: `member` (read/write) or `readonly`
- Optional expiry date
- Label for the key

**Routes (new):**
```
GET    /api/organizations/{org_id}/api-keys          List org's keys
POST   /api/organizations/{org_id}/api-keys          Create key (org admin only)
DELETE /api/organizations/{org_id}/api-keys/{key_id} Revoke
POST   /api/organizations/{org_id}/api-keys/{key_id}/rotate
```

**UI:** Org admin settings — "API Keys" card, mirrors GitHub PAT management.

---

### 3. Ingest Quotas & File Limits — Per-Org

**Current state:**
```
INGEST_ORG_CHUNK_QUOTA      (env var, global default — 0 means unlimited per org)
INGEST_PARSE_MAX_FILE_BYTES (default 128 MiB, global)
INGEST_PARSE_MAX_SECTION_BYTES (default 32 MiB, global)
```
Files: `src/local_rag/ingest/limits_env.py:9-47`, `src/local_rag/ingest/org_quota.py`

**Gap:** All orgs share the same quota. Cannot give enterprise orgs higher limits.

**Abstraction — `org_ingest_config` table:**
```sql
CREATE TABLE org_ingest_config (
    org_id                  TEXT PRIMARY KEY REFERENCES organizations(org_id),
    chunk_quota             INT,         -- NULL = use platform default (0 env = unlimited)
    max_file_bytes          BIGINT,      -- NULL = use platform default
    max_section_bytes       BIGINT,      -- NULL = use platform default
    max_concurrent_jobs     INT DEFAULT 2,
    max_files_per_start     INT,         -- NULL = use platform default (ingest queue)
    max_staged_bytes        BIGINT,      -- NULL = use platform default (ingest queue)
    allowed_extensions      JSONB,       -- NULL = use platform default list
    updated_at              TIMESTAMPTZ DEFAULT now()
);
```

**UI:** Platform admin page — per-org quota panel. Org admin sees read-only view of their limits.

**Routes:**
```
GET/PATCH /api/admin/organizations/{org_id}/ingest-config
GET       /api/organizations/{org_id}/ingest-config   (read-only for org admin)
```

---

### 4. Webhook Management — Per-Org

**Current state:**
- Webhook URL is passed per-ingest-job (already per-org at call time)
- Webhook **secret** is `INGEST_WEBHOOK_SECRET` — ONE global secret for all orgs
- Retry policy hardcoded: 3 attempts, backoff (5s, 30s, 120s)
- Timeout: `INGEST_WEBHOOK_TIMEOUT_SECONDS` — global

Files: `api/jobs/ingest_webhooks.py:16-17,39,58`

**Gap:** Every org's webhook uses the same HMAC secret. A compromised secret exposes all orgs.

**Abstraction — `org_webhook_config` table:**
```sql
CREATE TABLE org_webhook_config (
    org_id              TEXT PRIMARY KEY REFERENCES organizations(org_id),
    webhook_url         TEXT,
    webhook_secret_enc  TEXT,       -- encrypted, per-org HMAC secret
    timeout_seconds     INT DEFAULT 10,
    max_attempts        INT DEFAULT 3,
    backoff_seconds     JSONB DEFAULT '[5, 30, 120]',
    enabled             BOOLEAN DEFAULT true,
    updated_at          TIMESTAMPTZ DEFAULT now()
);
```

**UI:** Org admin settings — "Webhooks" card with:
- Endpoint URL input
- Secret (password field, masked after save)
- Timeout + retry settings (advanced section)
- Test webhook button

**Routes:**
```
GET/PUT   /api/organizations/{org_id}/webhook
POST      /api/organizations/{org_id}/webhook/test
DELETE    /api/organizations/{org_id}/webhook
```

---

## P2 — Important for Multi-Tenant Maturity

### 5. Auth Providers / SSO — Per-Org OIDC/SAML

**Current state:**
Email/password only. No SSO. No MFA.  
Files: `api/routes/auth.py`, `src/local_rag/security/jwt_auth.py`

**Gap:** Enterprise orgs cannot bring their own IdP (Okta, Azure AD, Google Workspace, etc.).

**Abstraction — `org_sso_config` table:**
```sql
CREATE TABLE org_sso_config (
    org_id              TEXT PRIMARY KEY REFERENCES organizations(org_id),
    provider            TEXT NOT NULL,    -- 'oidc' | 'saml'
    discovery_url       TEXT,             -- OIDC discovery endpoint
    client_id           TEXT,
    client_secret_enc   TEXT,             -- encrypted
    saml_metadata_url   TEXT,
    saml_entity_id      TEXT,
    enabled             BOOLEAN DEFAULT false,
    force_sso           BOOLEAN DEFAULT false,  -- block email/password if true
    created_at          TIMESTAMPTZ DEFAULT now(),
    updated_at          TIMESTAMPTZ DEFAULT now()
);
```

**UI:** Org admin settings — "Single Sign-On" card:
- Provider selector (OIDC / SAML)
- Discovery URL / Metadata URL
- Client ID + Secret
- Test connection button
- "Require SSO" toggle

**Routes:**
```
GET/PUT  /api/organizations/{org_id}/sso
POST     /api/organizations/{org_id}/sso/test
DELETE   /api/organizations/{org_id}/sso
```

---

### 6. Password Policy — Per-Org

**Current state:**
No org-configurable password policy. API layer enforces `min_length=8` on register and change-password (`api/routes/auth.py`). Kernel `user_store.py` hashes any string passed — no complexity or rotation checks.

Files: `src/local_rag/security/user_store.py`, `api/routes/auth.py`

**Gap:** Enterprise orgs cannot enforce their security policy (min length, complexity, rotation).

**Abstraction — `org_security_config` table:**
```sql
password_min_length         INT DEFAULT 8,
password_require_numbers    BOOLEAN DEFAULT false,
password_require_uppercase  BOOLEAN DEFAULT false,
password_require_special    BOOLEAN DEFAULT false,
password_max_age_days       INT,   -- NULL = never expires
mfa_required                BOOLEAN DEFAULT false,
session_timeout_minutes     INT DEFAULT 10080,  -- 7 days
```

**UI:** Org admin settings — "Security Policy" card.

---

### 7. Feature Flags — Per-Org Toggles

**Current state:**
All features enabled/disabled via global env vars (canonical registry keys in parentheses):
```
RESCUE_MODE                  (legacy: RETRIEVAL_ENABLE_RESCUE; default auto/off)
RETRIEVAL_AUDIT_MODE         (legacy: RETRIEVAL_AUDIT_ENABLED; default on/auto)
PII_RESPONSE_REDACT          (default False)
MCP_REQUIRE_LOCAL_INFERENCE  (default True)
INGEST_ENRICH_METADATA       (default False)
INGEST_QUARANTINE_SUSPICIOUS (default False)
```
Files: `src/local_rag/config.py`, `src/local_rag/core/config_registry/retrieval_fields.py`,
`src/local_rag/core/config_registry/security_fields.py`

**Gap:** Cannot give one org access to LLM metadata enrichment while keeping another on a basic tier.

**Abstraction — `org_feature_flags` table:**
```sql
CREATE TABLE org_feature_flags (
    org_id                      TEXT PRIMARY KEY REFERENCES organizations(org_id),
    retrieval_rescue_enabled     BOOLEAN DEFAULT false,
    retrieval_audit_mode         TEXT DEFAULT 'auto',
    pii_redaction_enabled        BOOLEAN DEFAULT false,
    metadata_enrichment_enabled  BOOLEAN DEFAULT false,
    quarantine_suspicious        BOOLEAN DEFAULT false,
    mcp_local_inference_required BOOLEAN DEFAULT true,
    updated_at                   TIMESTAMPTZ DEFAULT now()
);
```

**UI:** Platform admin — per-org feature flag panel (not visible to org admin).

**Routes:**
```
GET/PATCH /api/admin/organizations/{org_id}/features
```

---

### 8. Document Source Connectors — Per-Org Registry

**Current state:**
Only two connectors exist and they are hardcoded:
1. `LocalFolderConnector` — files: `src/local_rag/ingest/connectors/local_folder.py`
2. `S3BucketConnector` — files: `src/local_rag/ingest/connectors/s3_bucket.py`

AWS credentials: `AWS_EXPECTED_BUCKET_OWNER` on S3 connector (global). `AWS_ENDPOINT_URL` applies to BM25 S3 backend only (`bm25_object_storage.py`), not the ingest S3 connector.

**Gap:** No SharePoint, Google Drive, Confluence, OneDrive, Slack, Jira. Cannot manage connector credentials per org.

**Abstraction — `org_connector_catalog` table (mirror model_catalog pattern):**
```sql
CREATE TABLE org_connector_catalog (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          TEXT NOT NULL REFERENCES organizations(org_id),
    connector_type  TEXT NOT NULL,  -- 's3' | 'sharepoint' | 'gdrive' | 'confluence' | ...
    display_name    TEXT NOT NULL,
    config          JSONB NOT NULL DEFAULT '{}',  -- bucket, site_url, folder_id, etc.
    credentials_enc TEXT,           -- encrypted JSON blob
    enabled         BOOLEAN DEFAULT true,
    last_synced_at  TIMESTAMPTZ,
    error_message   TEXT,
    created_at      TIMESTAMPTZ DEFAULT now(),
    updated_at      TIMESTAMPTZ DEFAULT now()
);
```

**Connector protocol** (mirror `VectorEngine` ABC):
```python
class DocumentConnector(ABC):
    @abstractmethod
    def list_files(self, since: datetime | None) -> list[ConnectorFile]: ...
    @abstractmethod
    def fetch_file(self, file_id: str) -> bytes: ...
    @abstractmethod
    def test_connection(self) -> bool: ...
```

**UI:** Org admin — "Data Sources" card:
- List connected sources with last sync time
- "Add Source" flow: select type → fill credentials → test → save
- Same UX as `OrgCloudInferencePanel`

**Routes:**
```
GET    /api/organizations/{org_id}/connectors
POST   /api/organizations/{org_id}/connectors
POST   /api/organizations/{org_id}/connectors/{id}/test
PATCH  /api/organizations/{org_id}/connectors/{id}/credentials
DELETE /api/organizations/{org_id}/connectors/{id}
POST   /api/organizations/{org_id}/connectors/{id}/sync   (trigger manual sync)
```

---

### 9. LLM Provider — Full Per-Org Abstraction

**Current state:**
LLM resolution in `src/local_rag/llm.py:62-86` checks env vars FIRST, catalog SECOND:
```python
provider = os.getenv("LLM_PROVIDER", ...)  # env wins
api_key  = os.getenv("LLM_API_KEY", ...)   # env wins
# Catalog only used if explicit model_id given
```

**Gap:** Orgs cannot bring their own OpenAI/Anthropic key. Platform admin manages one global LLM key.

**Abstraction:** Extend `model_catalog` to fully support per-org LLM credentials:
- Add `ONLINE_LLM` class rows per org (same as cloud embedding/reranking already does)
- Fix `llm.py` resolution: catalog-first, env-fallback
- Add per-org LLM connect UI (mirrors `OrgCloudInferencePanel`)

**UI:** Org admin settings — "LLM Providers" card:
- List available online LLMs (from vendor catalog)
- "Connect" button per provider → paste API key → save
- Shows which model is active for this org

This is a **small fix** since the `model_catalog` table and `org_model_catalog` routes already exist — the LLM resolution order just needs to be corrected.

---

### 10. BM25 Storage Backend — Per-Org

**Current state:**
```
BM25_STORAGE_BACKEND  (local | s3 | gcs — env only; gcs raises NotImplementedError)
BM25_BUCKET_NAME      (env only)
BM25_PREFIX           (default "bm25/", env only)
```
Files: `src/local_rag/index/bm25_object_storage.py:14-155`

**Gap:** All orgs share the same BM25 storage backend. Cannot put org A on S3 and org B on local disk.

**Abstraction:** Add BM25 config to `org_ingest_config` or a separate `org_bm25_config` table:
```sql
bm25_backend        TEXT DEFAULT 'local',   -- 'local' | 's3' | 'gcs'
bm25_bucket         TEXT,
bm25_prefix         TEXT DEFAULT 'bm25/',
bm25_credentials_enc TEXT,   -- encrypted AWS/GCS credentials
```

**UI:** Platform admin — storage settings per org (advanced).

---

### 11. Retrieval Tuning — Canvas + Per-Org UI

**Current state:**
21 retrieval config fields all have `api_put_allowed=True` and `live_apply_safe=True` — they are already API-configurable with no restart needed via `PUT /api/config` (platform admin, server-wide `.env`). Platform UI exists: `RetrievalSettingsCard` in Settings. Per-org UI panel does not exist.
Files: `src/local_rag/core/config_registry/retrieval_fields.py`, `ui/src/pages/settings/RetrievalSettingsCard.jsx`

**Fields missing from canvas:**
| Field | Default | Impact |
|-------|---------|--------|
| `VECTOR_FETCH_PER_QUERY` | 10 | How many vectors to fetch before rerank |
| `RERANK_POOL_MULTIPLIER` | 4 | Rerank pool = fetch × multiplier |
| `RRF_K` | 60 | RRF fusion constant |
| `RRF_WEIGHT_DENSE` | 1.0 | Dense vs sparse balance |
| `RRF_WEIGHT_SPARSE` | 1.0 | Dense vs sparse balance |
| `RERANK_INSTRUCTION` | (prompt text) | System prompt for reranker |
| `RETRIEVAL_RESCUE_TOPN_MULTIPLIER` | 2 | Rescue fallback expansion |

**Gap:** Canvas lacks advanced fields; power users can use per-org retrieval tuning (`OrgRetrievalConfigPanel`), manifest YAML, or platform `.env`.

**Fix (canvas):** Extend canvas `retrieve` block in `pipeline_field_schema.py` with these fields (already wired in config registry, zero backend work needed).

**Per-org:** `org_retrieval_config` table + `GET/PATCH/DELETE /api/organizations/{org_id}/retrieval-config` + `OrgRetrievalConfigPanel` on tenant home (settings:manage). Runtime injection via `org_retrieval_env_updates` in `resolver.py`.

---

### 12. Generation Defaults — Per-Org

**Current state:**
`temperature` and `max_output_tokens` are in the manifest but not in the canvas inspector.
Files: `src/local_rag/design/pipeline_field_schema.py:177-192` — only `context_profile` exposed.

**Gap:** Org-wide generation defaults are not in the UI (canvas fix below is per-library only).

**Fix (canvas):** Extend canvas `generator` block with:
- `temperature` (float slider, 0–2)
- `max_output_tokens` (integer, 100–32000)

**Fix (org-wide, future):** Org infrastructure defaults UI or `org_generation_config` table.

Zero backend work for canvas — already compile-ready in `compiler.py`.

---

## P3 — Nice-to-Have

### 13. Observability — Per-Org OTLP Endpoint

**Current state:**
Single global `OTEL_EXPORTER_OTLP_ENDPOINT` env var.  
Files: `src/local_rag/telemetry/setup.py:10-29`

**Abstraction:** Allow enterprise orgs to ship their own traces to their own observability stack (Datadog, Grafana Cloud, etc.).

```sql
CREATE TABLE org_telemetry_config (
    org_id              TEXT PRIMARY KEY,
    otlp_endpoint       TEXT,
    otlp_headers_enc    TEXT,   -- encrypted JSON {key: value}
    enabled             BOOLEAN DEFAULT false
);
```

---

### 14. Custom User Roles — Per-Org RBAC

**Current state:**
Two roles hardcoded: `member` / `org_admin`.  
Files: `src/local_rag/security/org_roles.py:9-11`

**Abstraction:** Allow org admins to define custom roles with specific permission sets:
```sql
CREATE TABLE org_custom_roles (
    id          UUID PRIMARY KEY,
    org_id      TEXT REFERENCES organizations(org_id),
    name        TEXT NOT NULL,
    permissions JSONB NOT NULL,  -- {can_ingest: true, can_search: true, ...}
    created_at  TIMESTAMPTZ
);
```

---

### 15. Audit Log Retention — Per-Org

**Current state:**
`data_audit_log` table exists with no TTL or retention policy.  
Files: `src/local_rag/db/schema_sql.py:149-172`

**Abstraction:** Add retention policy per org:
```sql
ALTER TABLE organizations ADD COLUMN audit_retention_days INT DEFAULT 365;
```
Background job purges rows older than `org.audit_retention_days` per org.

---

## Implementation Order

Following the same pattern as vector DB catalog:

| # | System | Table | Routes | UI Component | Priority |
|---|--------|-------|--------|--------------|----------|
| 1 | Rate Limiting | `org_rate_limit_config` | `/org/{id}/rate-limits` | `OrgRateLimitPanel` | P1 |
| 2 | API Key Self-Service | (extend `api_keys`) | `/org/{id}/api-keys` | `OrgApiKeysPanel` | P1 |
| 3 | Ingest Quotas | `org_ingest_config` | `/org/{id}/ingest-config` | `OrgIngestConfigPanel` | P1 |
| 4 | Webhooks | `org_webhook_config` | `/org/{id}/webhook` | `OrgWebhookPanel` | P1 |
| 5 | LLM Provider fix | (extend `model_catalog`) | (existing routes) | (existing UI) | P2 |
| 6 | Retrieval Tuning UI | (none needed) | (none needed) | Extend canvas block | P2 |
| 7 | Generation Defaults UI | (none needed) | (none needed) | Extend canvas block | P2 |
| 8 | SSO / OIDC | `org_sso_config` | `/org/{id}/sso` | `OrgSsoPanel` | P2 |
| 9 | Password Policy | `org_security_config` | `/org/{id}/security` | `OrgSecurityPanel` | P2 |
| 10 | Feature Flags | `org_feature_flags` | `/admin/org/{id}/features` | `AdminOrgFeaturesPanel` | P2 |
| 11 | Document Connectors | `org_connector_catalog` | `/org/{id}/connectors` | `OrgConnectorsPanel` | P2 |
| 12 | BM25 Storage | `org_bm25_config` | `/admin/org/{id}/storage` | `AdminOrgStoragePanel` | P3 |
| 13 | Observability | `org_telemetry_config` | `/org/{id}/telemetry` | `OrgTelemetryPanel` | P3 |
| 14 | Custom Roles | `org_custom_roles` | `/org/{id}/roles` | `OrgRolesPanel` | P3 |
| 15 | Audit Retention | (add column to `organizations`) | (extend org PATCH) | Org settings card | P3 |

---

## Key Architectural Pattern (Same for All of the Above)

Every system above follows the same implementation shape:

```
1. Alembic migration  →  new table (org_id FK, encrypted sensitive fields)
2. Types file         →  frozen dataclass + status enums
3. Store file         →  CRUD + org-scoped lookup with vendor fallback
4. Service file       →  business logic, payload builders
5. API routes         →  /admin/* (platform admin) + /organizations/{org_id}/* (org admin)
6. UI component       →  mirrors OrgCloudInferencePanel or VectorBackendSelector
7. Factory update     →  runtime reads from DB first, env var second
```

The only thing that changes between systems is the specific fields in step 1 and the specific runtime consumer in step 7.

---

## What Does NOT Need Abstraction

These should stay global (changing per-org creates more problems than it solves):

| System | Reason to Keep Global |
|--------|-----------------------|
| JWT secret key | Single signing authority needed |
| JWT algorithm | Must be consistent across all tokens |
| Database URL (main Postgres) | Platform infrastructure |
| Redis URL | Platform infrastructure |
| Model server URLs | Shared inference fleet |
| CORS origins | Tied to deployment domain |
| Bootstrap credentials | Dev-only, one-time |
| Log file paths | Filesystem layout, not org concern |

---

## Verification updates (2026-06-14)

Codebase audit corrections applied to this document:

- Vector DB catalog is **implemented** (migration, org/admin API, resolve layer); org-admin UI mounted on Organization → Infrastructure.
- Rate-limit abstraction uses **four** policy kinds matching `RateLimitPolicyKind` in `policy.py`.
- Ingest config abstraction adds `max_section_bytes`, `max_files_per_start`, `max_staged_bytes`.
- Feature-flag env names aligned to config registry (`RESCUE_MODE`, `RETRIEVAL_AUDIT_MODE`).
- Password policy, BM25 gcs, AWS endpoint scope, chunk quota default `0`, and API key role defaults clarified.
- Retrieval/generation sections distinguish canvas fixes vs future per-org work.

*End of analysis. Findings derived from direct file reads across `src/local_rag/`, `api/`, and `ui/`.*
