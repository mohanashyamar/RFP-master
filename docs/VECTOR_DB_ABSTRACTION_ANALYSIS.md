# Vector Database Abstraction Layer — Deep Codebase Analysis

> **Purpose:** Complete technical analysis of the current vector database implementation,
> the model catalog pattern to mirror, and the exact change surface for building a
> first-class vector DB abstraction layer with org-level provisioning.
>
> **Date:** 2026-06-14  
> **Scope:** All of `src/local_rag/`, `api/`, `ui/` — excluding tests

---

## 1. Current State Summary

### What Already Exists

Three ABCs/protocols are already defined and all three backends implement them:

| Interface | File | Methods |
|-----------|------|---------|
| `VectorEngine` (ABC) | `src/local_rag/index/vector_engine.py` | `create_collection`, `upsert`, `query`, `count`, `iter_batches`, `is_ready` |
| `RetrievalProvider` (Protocol) | `src/local_rag/retrieval/providers/protocol.py` | `name`, `is_ready`, `reload`, `search` |
| `IndexBackend` (Protocol) | `src/local_rag/index/backend.py` | `load`, `is_ready`, `status`, `hybrid_search` |

Each backend implements all three:

| Backend | VectorEngine | RetrievalProvider | IndexBackend |
|---------|-------------|------------------|--------------|
| Chroma | `ChromaEngine` | `ChromaDenseProvider` | `ChromaBm25Backend` |
| pgvector | `PgVectorEngine` | `PgVectorDenseProvider` | `PgVectorBm25Backend` |
| Qdrant | `QdrantEngine` | `QdrantDenseProvider` / `QdrantHybridProvider` | `QdrantBm25Backend` |

### What Is Missing (The Problem)

The abstraction layer exists at the **type level** but not at the **provisioning level**:

1. **Credentials are raw env vars** — `QDRANT_URL`, `QDRANT_API_KEY`, `CHROMA_HOST`, `PGVECTOR_DSN` — not per-org encrypted DB rows
2. **Backend selection** is driven by `ACTIVE_VECTOR_BACKEND` env var or manifest, not per-org DB config
3. **`vector_backend_config` table exists** but only tracks migration job status — not credentials or provisioning
4. **No provisioning flow** — orgs cannot supply their own Qdrant/Chroma credentials via UI
5. **No vendor-hosted provisioning** — admins have no UI to register a vendor-managed instance for an org
6. **`VectorBackendSelector.jsx` only switches backends** — does not provision credentials

---

## 2. The Three Backends — Deep Implementation Detail

### 2.1 Backend Selection Resolution Order

**File:** `src/local_rag/index/vector_engine.py:15-35`

```
Priority 1: manifest.index["backend"]         (project-level override)
Priority 2: resolve_org_vector_backend(org_id) (per-org DB config, only if status=COMPLETE)
Priority 3: ACTIVE_VECTOR_BACKEND env var      (platform default, defaults to "pgvector")
Priority 4: hardcoded "pgvector"               (final fallback)
```

This is the **exact function** that needs to change to read from `vector_db_catalog`.

### 2.2 Credential Resolution Per Backend

#### pgvector
```
manifest.index.connection["dsn_env"]  →  os.getenv(that_value)
  fallback: PGVECTOR_DSN env var
  fallback: DATABASE_URL env var
```
- **Files:** `src/local_rag/db/pgvector_pool.py:16-33`
- Pool: `psycopg_pool.ConnectionPool`, min/max from `PGVECTOR_POOL_MIN_SIZE` / `PGVECTOR_POOL_MAX_SIZE`
- Table name: `manifest.index.connection["table"]` → fallback `PGVECTOR_TABLE` env → default `"kb_chunks"`

#### Qdrant
```
manifest.index.connection["url_env"]  →  os.getenv(that_value)
  fallback: QDRANT_URL env var
API key: QDRANT_API_KEY env var (optional, no fallback)
Collection: manifest.index["collection"] → QDRANT_COLLECTION env → active_collection_name()
```
- **Files:** `src/local_rag/index/dense/qdrant_store.py:25-48`, `src/local_rag/index/dense/qdrant_client_helpers.py:11-13`
- Client: `QdrantClient(url=..., api_key=..., timeout=30.0)`

#### Chroma
```
CHROMA_HOST (required — raises RuntimeError if missing: "CHROMA_HOST is required")
CHROMA_PORT (default: 8000)
CHROMA_SSL  (default: false)
CHROMA_TENANT / CHROMA_DATABASE (per-org: derived from org_id via org_tenant() / org_database())
```
- **Files:** `src/local_rag/vectorstore/chroma_client.py:16-35`
- Per-org isolation: HTTP tenant+database scoped client via `provision_org_chroma(org_id, database_name)`

### 2.3 Org Isolation Model (All Three Backends)

All three backends enforce org isolation but via different mechanisms:

| Backend | Isolation Method |
|---------|-----------------|
| pgvector | `WHERE org_id = %s` SQL clause on every query/delete |
| Qdrant | `FieldCondition(key="org_id", match=MatchValue(value=org_id))` on every query |
| Chroma | Separate HTTP tenant+database per org (`provision_org_chroma()`) |

`OrgIsolationError` raised if org_id mismatch detected in upsert payloads (all three backends).

### 2.4 Dense Store Factories

**File:** `src/local_rag/index/dense/factory.py:24-44`

```python
if name == "pgvector":  → PgVectorDenseStore.from_runtime_config()
if name == "qdrant":    → QdrantDenseStore.from_runtime_config()
default:                → Chroma via get_db()._collection
```

`from_runtime_config()` on each store reads credentials from env vars at construction time. **This is the key injection point** for the catalog-based credential lookup.

### 2.5 Retrieval Provider Registry

**File:** `src/local_rag/retrieval/providers/registry.py`

```python
_BACKEND_DEFAULT_DENSE = {
    "chroma":    "chroma-dense",
    "pgvector":  "pgvector-dense",
    "qdrant":    "qdrant-dense",
}
```

Provider name → class mapping in `build_weighted_providers()`:
- `"chroma-dense"`   → `ChromaDenseProvider(store)`
- `"pgvector-dense"` → `PgVectorDenseProvider()`
- `"qdrant-dense"`   → `QdrantDenseProvider()`
- `"qdrant-hybrid"`  → `QdrantHybridProvider()`

---

## 3. Complete Environment Variable Change Surface

Every env var that will be replaced or augmented by the catalog:

| Env Var | Backend | Files (line numbers) | Replaced By |
|---------|---------|----------------------|-------------|
| `ACTIVE_VECTOR_BACKEND` | all | `vector_engine.py:32`, `config_registry/storage_fields.py:29` | `vector_db_catalog.db_type` per org |
| `PGVECTOR_DSN` | pgvector | `pgvector_pool.py:33,65,92`, `validator_checks.py:26`, `environment.py:50` | `vector_db_catalog.connection_string_enc` |
| `PGVECTOR_TABLE` | pgvector | `pgvector_store.py:29`, `pgvector_engine.py:29`, `environment.py:50` | `vector_db_catalog.extra_config["table"]` |
| `DATABASE_URL` | pgvector | `pgvector_pool.py:33` (fallback) | Kept as system default for vendor pgvector |
| `QDRANT_URL` | qdrant | `qdrant_store.py:36`, `qdrant_engine.py:26,40`, `org/storage.py:97`, `environment.py:80`, `validator_checks.py:33` | `vector_db_catalog.endpoint` |
| `QDRANT_API_KEY` | qdrant | `qdrant_client_helpers.py:12` | `vector_db_catalog.api_key_enc` |
| `QDRANT_COLLECTION` | qdrant | `qdrant_store.py:48` | `vector_db_catalog.collection_name` |
| `CHROMA_HOST` | chroma | `chroma_client.py:16,23,29`, `health.py:82`, `runtime/public_urls.py:25,51`, `runtime/chroma_status.py:12`, `runtime_status.py:59`, `ingest/pipeline_log.py:30` | `vector_db_catalog.endpoint` (host part) |
| `CHROMA_PORT` | chroma | `chroma_client.py:30,35`, `runtime/public_urls.py:52,149`, `runtime/chroma_status.py:13`, `ingest/pipeline_log.py:31` | `vector_db_catalog.extra_config["port"]` |
| `CHROMA_SSL` | chroma | `chroma_client.py:35`, `runtime/public_urls.py:53`, `runtime/chroma_status.py:14` | `vector_db_catalog.extra_config["ssl"]` |
| `CHROMA_TENANT` | chroma | `config_builder.py:122`, `snapshot.py:63`, `vectorstore/cache.py:37`, `project/loader.py:245`, `storage_fields.py:60` | Derived from org_id (unchanged) |
| `CHROMA_DATABASE` | chroma | `config_builder.py:123`, `snapshot.py:67`, `vectorstore/cache.py:38`, `project/loader.py:246`, `storage_fields.py:69` | Derived from org_id (unchanged) |
| `RETRIEVAL_PROVIDERS` | all | `registry.py:46` | Derived from active catalog row's db_type |

### Backward Compatibility Rule
Env vars remain as **fallback** for the vendor/default pgvector instance. The catalog takes priority. This means zero breaking changes during rollout.

---

## 4. Complete Code Change Surface (File by File)

### 4.1 Core Backend Resolution — Must Change

| File | Line(s) | What Changes |
|------|---------|--------------|
| `src/local_rag/index/vector_engine.py` | 15-35 | `resolve_active_vector_backend()` reads from `vector_db_catalog` instead of env var |
| `src/local_rag/index/vector_engine.py` | 84-97 | `get_vector_engine()` passes credentials from catalog row to engine constructor |
| `src/local_rag/index/dense/factory.py` | 24-44 | `resolve_runtime_dense_store()` injects catalog credentials into `from_runtime_config()` |
| `src/local_rag/index/registry.py` | 54-64 | `resolve_backend_name()` reads from catalog, not just manifest/env |
| `src/local_rag/retrieval/providers/registry.py` | 42-67 | `_default_provider_names()` derives from catalog row |

### 4.2 Credential Injection Points — Must Change

| File | Line(s) | What Changes |
|------|---------|--------------|
| `src/local_rag/db/pgvector_pool.py` | 16-33 | `resolve_pgvector_dsn()` checks catalog first, env fallback |
| `src/local_rag/index/dense/qdrant_store.py` | 25-48 | `_qdrant_url()` and `_collection_name()` check catalog first |
| `src/local_rag/index/engines/qdrant_engine.py` | 26 | `_qdrant_url()` checks catalog first |
| `src/local_rag/index/dense/qdrant_client_helpers.py` | 11-13 | `qdrant_api_key()` checks catalog first |
| `src/local_rag/vectorstore/chroma_client.py` | 16-35 | `_chroma_connection_settings()` checks catalog first |

### 4.3 Ingest Pipeline — Must Change

| File | Line(s) | What Changes |
|------|---------|--------------|
| `src/local_rag/ingest/index_persist.py` | 14-28 | `resolve_ingest_backend_name()` uses catalog |
| `src/local_rag/ingest/incremental.py` | 397-414 | `_resolve_dense_store()` injects catalog credentials |
| `src/local_rag/ingest/build_db_flow.py` | 432 | `resolve_ingest_backend_name()` indirectly via above |

### 4.4 Operations & Health — Must Change

| File | Line(s) | What Changes |
|------|---------|--------------|
| `src/local_rag/index/operations.py` | 22-24 | Backend name from catalog |
| `src/local_rag/health.py` | 82 | Check catalog for active backend, not CHROMA_HOST presence |
| `src/local_rag/index/runtime_status.py` | 57-71 | Backend check from catalog |

### 4.5 Org Storage Config — Must Change

| File | Line(s) | What Changes |
|------|---------|--------------|
| `src/local_rag/org/storage.py` | 70-99, 173 | `project_index_block()` uses catalog credentials |
| `src/local_rag/design/schema.py` | 26, 151 | `VECTOR_PROVIDERS` frozenset stays, no change needed |
| `src/local_rag/design/validator_checks.py` | 17-37 | Validators check catalog, not raw env vars |
| `src/local_rag/project/manifest.py` | 323 | Default backend in new project manifest (chroma → from catalog) |
| `src/local_rag/project/loader.py` | 480 | Fallback default from catalog |

### 4.6 Hardcoded Backend String Literals — All Locations

```
vector_engine.py:12     _VALID_BACKENDS = frozenset({"pgvector", "chroma", "qdrant"})
vector_engine.py:91-95  if resolved == "chroma" / "qdrant" / "pgvector"
registry.py:11-14       _BACKENDS dict keys
registry.py:17-19       _BACKEND_DEFAULT_DENSE dict
registry.py:82-84       provider weight lookup
registry.py:92-104      build_weighted_providers() provider instantiation
operations.py:25        if backend == "chroma"
factory.py:27,31        if name == "pgvector" / "qdrant"
index_persist.py:20,25  hardcoded "chroma" defaults
incremental.py:397-414  3-way backend branching
org/storage.py:74       default provider="chroma"
database_migration.py:32 _VALID_TARGETS frozenset
```

---

## 5. The Model Catalog Pattern — Exact Mirror

### 5.1 Architecture Layers

```
model_catalog_types.py      →  vector_db_catalog_types.py
model_catalog_store.py      →  vector_db_catalog_store.py
model_catalog_org.py        →  vector_db_catalog_org.py        (BYOD + vendor-connect)
model_catalog_service.py    →  vector_db_catalog_service.py
api/routes/model_catalog.py →  api/routes/admin_vector_db.py   (platform admin)
api/routes/org_model_catalog.py → api/routes/org_vector_db.py  (org admin)
```

### 5.2 Database Schema

**New table: `vector_db_catalog`**

```sql
CREATE TABLE vector_db_catalog (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id          TEXT REFERENCES organizations(org_id) ON DELETE CASCADE,
    -- NULL = vendor-managed (admin provisioned), SET = org-managed (BYOD)

    db_type         TEXT NOT NULL,   -- 'pgvector' | 'chroma' | 'qdrant'
    hosting         TEXT NOT NULL,   -- 'vendor' | 'byod'
    status          TEXT NOT NULL DEFAULT 'active',
    -- 'active' | 'deactivated' | 'failed'

    display_name    TEXT,
    endpoint        TEXT,            -- HTTP URL for Qdrant/Chroma
    port            INT,             -- for Chroma HTTP
    api_key_enc     TEXT,            -- encrypted, for Qdrant API key
    connection_string_enc TEXT,      -- encrypted, for pgvector DSN
    collection_name TEXT,            -- Qdrant collection / Chroma database
    extra_config    JSONB NOT NULL DEFAULT '{}'::jsonb,
    -- table name, ssl, pool sizes, timeout — backend-specific

    is_default      BOOLEAN NOT NULL DEFAULT false,
    -- only one row per (org_id or NULL) can be default

    error_message   TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    activated_at    TIMESTAMPTZ,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One default per scope (vendor or org)
CREATE UNIQUE INDEX uq_vector_db_catalog_default
    ON vector_db_catalog (COALESCE(org_id, ''), db_type)
    WHERE is_default = true;

-- Org scoped lookup
CREATE INDEX ix_vector_db_catalog_org_status
    ON vector_db_catalog (org_id, status);
```

**Migrate existing `vector_backend_config`:**
- Keep the table for migration job tracking (it owns job status / progress)
- `vector_db_catalog` owns provisioning (credentials, selection)
- They are separate concerns

### 5.3 Types

**File: `src/local_rag/db/vector_db_catalog_types.py`**

```python
class VectorDbType(StrEnum):
    PGVECTOR = "pgvector"
    CHROMA   = "chroma"
    QDRANT   = "qdrant"

class VectorDbHosting(StrEnum):
    VENDOR = "vendor"   # Platform hosts it; admin provisions
    BYOD   = "byod"     # Org hosts it; org provides credentials

class VectorDbStatus(StrEnum):
    ACTIVE      = "active"
    DEACTIVATED = "deactivated"
    FAILED      = "failed"

@dataclass(frozen=True)
class VectorDbCatalogRow:
    id: str
    org_id: str | None          # NULL = vendor-managed
    db_type: VectorDbType
    hosting: VectorDbHosting
    status: VectorDbStatus
    display_name: str | None
    endpoint: str | None        # Qdrant URL or Chroma host
    port: int | None            # Chroma port
    api_key_enc: str | None     # Encrypted
    connection_string_enc: str | None  # Encrypted (pgvector DSN)
    collection_name: str | None
    extra_config: dict          # ssl, table, pool sizes, timeout
    is_default: bool
    error_message: str | None
    created_at: datetime | None
    activated_at: datetime | None
    updated_at: datetime | None

class VectorDbCatalogError(RuntimeError): ...
class VectorDbNotFoundError(VectorDbCatalogError): ...
class VectorDbConnectionError(VectorDbCatalogError): ...
```

### 5.4 Store

**File: `src/local_rag/db/vector_db_catalog_store.py`**

Functions to implement (mirror of `model_catalog_store.py`):

```python
def is_vector_db_catalog_enabled() -> bool
def insert_vector_db_row(*, db_type, hosting, org_id, display_name,
                          endpoint, port, api_key_plain, connection_string_plain,
                          collection_name, extra_config, is_default) -> VectorDbCatalogRow
def get_active_vector_db(org_id: str | None) -> VectorDbCatalogRow | None
    # org_id SET  → lookup org-scoped, fallback to vendor
    # org_id NULL → lookup vendor default
def list_vector_db_rows(*, org_id, status) -> list[VectorDbCatalogRow]
def set_vector_db_status(id, status, *, error_message) -> None
def update_vector_db_credentials(id, *, api_key_plain, connection_string_plain) -> None
def delete_vector_db_row(id) -> None
def decrypt_vector_db_api_key(row: VectorDbCatalogRow) -> str
def decrypt_vector_db_connection_string(row: VectorDbCatalogRow) -> str
```

**Org scoping (mirror of `_org_scope_clause`):**
```python
# Lookup: try org-scoped first, fallback to vendor
def get_active_vector_db(org_id: str | None) -> VectorDbCatalogRow | None:
    if org_id:
        row = _get_scoped(org_id=org_id, status="active")
        if row: return row
    return _get_scoped(org_id=None, status="active")  # vendor default
```

### 5.5 Org Operations

**File: `src/local_rag/db/vector_db_catalog_org.py`**

```python
def provision_vendor_db(db_type, display_name, endpoint, port,
                         api_key_plain, connection_string_plain,
                         collection_name, extra_config) -> VectorDbCatalogRow
    # org_id=None (vendor-managed), hosting='vendor'

def connect_org_to_vendor_db(org_id, vendor_catalog_id) -> VectorDbCatalogRow
    # Creates org-scoped row pointing to same endpoint as vendor row
    # org_id=SET, hosting='vendor', copies credentials

def provision_org_byod(org_id, db_type, display_name,
                        endpoint, port, api_key_plain,
                        connection_string_plain, collection_name,
                        extra_config) -> VectorDbCatalogRow
    # org_id=SET, hosting='byod', org provides own credentials

def disconnect_org_db(org_id, catalog_id) -> None
def update_org_db_credentials(org_id, catalog_id, ...) -> VectorDbCatalogRow
def list_org_vector_dbs(org_id) -> list[VectorDbCatalogRow]
def list_vendor_vector_dbs() -> list[VectorDbCatalogRow]
```

### 5.6 Service

**File: `api/services/vector_db_catalog_service.py`**

```python
def provision_vendor_db(...) -> dict          # Admin provisions vendor-hosted instance
def list_vendor_dbs() -> list[dict]           # Admin: list all vendor instances
def activate_vendor_db(catalog_id) -> dict
def deactivate_vendor_db(catalog_id) -> dict
def remove_vendor_db(catalog_id) -> dict

def list_org_dbs(org_id) -> dict              # {connectable: [...], connected: [...]}
def connect_org_to_vendor(org_id, vendor_id) -> dict
def provision_org_byod(org_id, db_type, ...) -> dict
def update_org_credentials(org_id, catalog_id, ...) -> dict
def disconnect_org_db(org_id, catalog_id) -> dict

def get_active_db_for_org(org_id) -> VectorDbCatalogRow | None

def admin_row_payload(row) -> dict            # Full fields for admin view
def org_row_payload(row) -> dict              # Safe fields for org view (no enc fields)
```

### 5.7 API Routes

**File: `api/routes/admin_vector_db.py`** (platform admin)

```
POST   /api/admin/vector-db/provision          Provision vendor-hosted instance
GET    /api/admin/vector-db                    List all vendor instances
PATCH  /api/admin/vector-db/{id}/activate      Activate
PATCH  /api/admin/vector-db/{id}/deactivate    Deactivate
DELETE /api/admin/vector-db/{id}               Remove
```

**File: `api/routes/org_vector_db.py`** (org admin)

```
GET    /api/organizations/{org_id}/vector-db              List available + connected
POST   /api/organizations/{org_id}/vector-db/connect      Connect to vendor instance
POST   /api/organizations/{org_id}/vector-db/byod         Provision BYOD
PATCH  /api/organizations/{org_id}/vector-db/{id}/credentials  Update BYOD credentials
DELETE /api/organizations/{org_id}/vector-db/{id}         Disconnect
```

**Request models:**

```python
class VendorDbProvisionRequest(BaseModel):
    db_type: str = Field(..., pattern="^(pgvector|chroma|qdrant)$")
    display_name: str = Field(..., min_length=1, max_length=128)
    endpoint: str | None = None         # URL for Qdrant/Chroma
    port: int | None = None             # Chroma port
    api_key: str | None = None          # Qdrant API key
    connection_string: str | None = None  # pgvector DSN
    collection_name: str | None = None
    extra_config: dict = Field(default_factory=dict)

class OrgVectorDbConnectRequest(BaseModel):
    vendor_catalog_id: str = Field(..., min_length=1)

class OrgVectorDbByodRequest(BaseModel):
    db_type: str = Field(..., pattern="^(pgvector|chroma|qdrant)$")
    display_name: str = Field(..., min_length=1, max_length=128)
    endpoint: str | None = None
    port: int | None = None
    api_key: str | None = None
    connection_string: str | None = None
    collection_name: str | None = None
    extra_config: dict = Field(default_factory=dict)

class OrgVectorDbCredentialsRequest(BaseModel):
    api_key: str | None = None
    connection_string: str | None = None
```

---

## 6. Factory/Runtime Integration — The Core Change

### 6.1 Updated `resolve_active_vector_backend()`

**File: `src/local_rag/index/vector_engine.py`**

Current logic reads env var. New logic:

```python
def resolve_active_vector_backend(manifest_backend=None, *, org_id=None) -> str:
    # Priority 1: manifest override (unchanged)
    if manifest_backend and manifest_backend in _VALID_BACKENDS:
        return manifest_backend

    # Priority 2: vector_db_catalog (NEW — replaces raw env var lookup)
    oid = org_id or get_active_org_id()
    if is_vector_db_catalog_enabled():
        row = get_active_vector_db(oid)   # org-scoped, fallback to vendor
        if row and row.status == VectorDbStatus.ACTIVE:
            return row.db_type

    # Priority 3: env var fallback (backward compat)
    env_val = os.getenv("ACTIVE_VECTOR_BACKEND", "").strip()
    if env_val in _VALID_BACKENDS:
        return env_val

    # Priority 4: pgvector default
    return "pgvector"
```

### 6.2 Updated `get_vector_engine()`

Engine constructors need credentials injected. New factory:

```python
def get_vector_engine(manifest_backend=None, *, org_id=None) -> VectorEngine:
    resolved = resolve_active_vector_backend(manifest_backend, org_id=org_id)
    oid = org_id or get_active_org_id()

    if resolved == "chroma":
        from ...index.engines.chroma_engine import ChromaEngine
        return ChromaEngine(org_id=oid)

    if resolved == "qdrant":
        from ...index.engines.qdrant_engine import QdrantEngine
        from ...db.vector_db_catalog_resolve import resolve_qdrant_url_from_catalog
        url = resolve_qdrant_url_from_catalog(oid) or os.getenv("QDRANT_URL")
        return QdrantEngine(url=url, org_id=oid)

    from ...index.engines.pgvector_engine import PgVectorEngine
    return PgVectorEngine()
```

### 6.3 Updated `PgVectorDenseStore.from_runtime_config()` and `QdrantDenseStore.from_runtime_config()`

Both factory classmethods currently read env vars directly. They need a `catalog_row` parameter path:

```python
@classmethod
def from_runtime_config(cls, *, catalog_row: VectorDbCatalogRow | None = None) -> PgVectorDenseStore:
    if catalog_row:
        dsn = decrypt_vector_db_connection_string(catalog_row)
        table = catalog_row.extra_config.get("table", "kb_chunks")
    else:
        dsn = resolve_pgvector_dsn()   # existing env var fallback
        table = _table_name()
    return cls(table=table, ...)
```

Same pattern for `QdrantDenseStore.from_runtime_config()`:

```python
@classmethod
def from_runtime_config(cls, *, catalog_row: VectorDbCatalogRow | None = None) -> QdrantDenseStore:
    if catalog_row:
        url = catalog_row.endpoint
        collection = catalog_row.collection_name or active_collection_name()
    else:
        url = _qdrant_url()     # existing env var fallback
        collection = _collection_name()
    return cls(url=url, collection=collection, ...)
```

---

## 7. UI Architecture

### 7.1 What Exists

**`VectorBackendSelector.jsx`** — backend switcher only (triggers data migration)
- Shows current active backend
- Dropdown to select target
- Triggers migration job, streams progress via SSE
- **Does NOT handle credentials** — this needs to be extended or replaced

**`OrgCloudInferencePanel.jsx`** — the exact UI pattern to mirror for provisioning
- Lists connectable (vendor) + connected (org) items
- Password inputs for credentials
- Connect/disconnect buttons
- Success/error messages

**`settings-ui.jsx`** — reusable form primitives: `Card`, `Label`, `Input`, `Select`

### 7.2 New Components Needed

#### `OrgVectorDbPanel.jsx` (mirrors `OrgCloudInferencePanel.jsx`)

**Location:** `ui/src/pages/settings/OrgVectorDbPanel.jsx`

**Sections:**
1. **Vendor-hosted** tab — list vendor instances, "Connect" button per instance
2. **Bring Your Own** tab — form: db_type selector + host/URL + port + API key + collection
3. **Active** indicator — which backend is currently active for this org

**API calls:**
```javascript
GET  /api/organizations/{orgId}/vector-db          → { connectable, connected }
POST /api/organizations/{orgId}/vector-db/connect  → { vendor_catalog_id }
POST /api/organizations/{orgId}/vector-db/byod     → { db_type, endpoint, api_key, ... }
PATCH /api/organizations/{orgId}/vector-db/{id}/credentials
DELETE /api/organizations/{orgId}/vector-db/{id}
```

#### `VendorVectorDbPanel.jsx` (mirrors `VendorModelCatalog.jsx`)

**Location:** `ui/src/pages/admin/VendorVectorDbPanel.jsx`

**Sections:**
1. List provisioned vendor instances with status
2. "Add instance" form: db_type + connection details
3. Activate/deactivate/remove actions

### 7.3 Org ID Flow (Unchanged Pattern)

```
getActiveOrgId()  →  X-Org-Id header  →  require_org_reader/admin(org_id)
```

All new routes follow the same auth pattern as `org_model_catalog.py`.

---

## 8. Encryption

**All sensitive fields encrypted using existing `db_crypto.py`:**

```python
# Write
api_key_enc = encrypt_text(api_key_plain) if api_key_plain else None
connection_string_enc = encrypt_text(conn_str_plain) if conn_str_plain else None

# Read (at runtime, inside factory)
api_key = decrypt_text(row.api_key_enc) if row.api_key_enc else ""
dsn     = decrypt_text(row.connection_string_enc) if row.connection_string_enc else ""
```

Requires `SMARTD_DB_ENCRYPTION_KEY` env var. Same as model catalog.

---

## 9. pgvector — The Default Case

pgvector is **always available, vendor-hosted, no provisioning needed**. The seeding strategy:

1. On first DB migration, insert a vendor-default pgvector row:
   ```python
   # org_id=NULL, hosting='vendor', is_default=True, db_type='pgvector'
   # connection_string_enc = encrypt(DATABASE_URL or PGVECTOR_DSN)
   ```
2. Every new org resolves to this vendor-default row automatically (org fallback → vendor)
3. Org can override by provisioning their own BYOD pgvector (org_id=SET)

This means: **zero behavior change for pgvector users during rollout**.

---

## 10. Execution Order

| # | Layer | New Files | Changed Files |
|---|-------|-----------|---------------|
| 1 | DB Migration | `alembic/versions/019_vector_db_catalog.py` | — |
| 2 | Types | `src/local_rag/db/vector_db_catalog_types.py` | — |
| 3 | Store | `src/local_rag/db/vector_db_catalog_store.py` | — |
| 4 | Org Ops | `src/local_rag/db/vector_db_catalog_org.py` | — |
| 5 | Service | `api/services/vector_db_catalog_service.py` | — |
| 6 | API Routes | `api/routes/admin_vector_db.py`, `api/routes/org_vector_db.py` | `api/app.py` (register routers) |
| 7 | Factory Integration | — | `src/local_rag/index/vector_engine.py`, `src/local_rag/index/dense/factory.py`, `src/local_rag/db/pgvector_pool.py`, `src/local_rag/index/dense/qdrant_store.py`, `src/local_rag/index/dense/qdrant_client_helpers.py`, `src/local_rag/vectorstore/chroma_client.py` |
| 8 | Ingest Integration | — | `src/local_rag/ingest/index_persist.py`, `src/local_rag/ingest/incremental.py` |
| 9 | Health/Status | — | `src/local_rag/health.py`, `src/local_rag/index/runtime_status.py` |
| 10 | UI — Org Panel | `ui/src/pages/settings/OrgVectorDbPanel.jsx` | `ui/src/pages/settings/VectorBackendSelector.jsx` (or replace with OrgVectorDbPanel) |
| 11 | UI — Admin Panel | `ui/src/pages/admin/VendorVectorDbPanel.jsx` | `ui/src/pages/admin/VendorModelCatalog.jsx` (add tab) |
| 12 | API Client | `ui/src/studio/vector-db-api.js` | — |

---

## 11. Files NOT to Touch

These files are either test-only, unrelated, or their changes are entirely derived from the above:

- `src/local_rag/index/engines/chroma_engine.py` — uses `chroma_client.py` (catalog-aware); credentials not passed at construction
- `src/local_rag/index/engines/pgvector_engine.py` — no change; DSN via catalog-aware pool
- `src/local_rag/index/engines/qdrant_engine.py` — catalog URL + API key via `build_qdrant_client(org_id=...)`
- `src/local_rag/retrieval/providers/chroma_dense.py` — no change
- `src/local_rag/retrieval/providers/pgvector_dense.py` — no change
- `src/local_rag/retrieval/providers/qdrant_dense.py` — no change
- `src/local_rag/index/filters_*.py` — filter translation, no change
- All BM25 files — no change
- `db_crypto.py` — used as-is, no change

---

## 12. Risk Areas

| Risk | Location | Mitigation |
|------|----------|-----------|
| Cache invalidation — `get_index_backend()` singleton caches by fingerprint | `registry.py:36-51` | Add `catalog_row.id` to fingerprint |
| pgvector pool created once at startup | `pgvector_pool.py:91-102` | Pool must be rebuilt when org's DSN changes |
| Chroma per-org tenant/database derived from org_id | `chroma_client.py:67-81` | Unchanged — tenant derivation stays org_id based |
| Migration job (`vector_backend_config`) still references backend by string | `database_migration.py:32` | Keep `_VALID_TARGETS` in sync with `VectorDbType` |
| SSE streaming during migration uses in-process dict + Redis | `vector_migration_state.py` | No change needed |
| `ACTIVE_VECTOR_BACKEND=pgvector` env var on existing deployments | `vector_engine.py:32` | Catalog takes priority over env var; env var is fallback |

---

## 13. Verification Addendum (2026-06-14)

Codebase audit corrections — **code wins** over earlier sections where they conflict.

### 13.1 Four runtime abstractions (not three)

| Layer | File | Role |
|-------|------|------|
| `DenseVectorStore` | `src/local_rag/contracts/dense_store.py` | Ingest writes + pgvector/qdrant retrieval |
| `VectorEngine` | `src/local_rag/index/vector_engine.py` | Migration CRUD |
| `IndexBackend` / `VectorStoreManager` | `src/local_rag/index/backend.py`, `src/local_rag/vectorstore/chroma_binding.py` | Hybrid search + BM25 sidecar |
| `RetrievalProvider` | `src/local_rag/retrieval/providers/protocol.py` | Search orchestration |

Catalog credential injection must hit **all four paths**.

### 13.2 `vector_backend_config` vs `vector_db_catalog`

| Table | Owns |
|-------|------|
| `vector_backend_config` | Per-org **activated backend** after migration (`COMPLETE`) + job status |
| `vector_db_catalog` | **Credentials**, endpoint, `db_type`, hosting (vendor/BYOD) |

Keep both; sync on migration `COMPLETE` and org connect.

### 13.3 Manifest override

`resolve_backend_name()` returns `index_config["backend"]` directly when set — bypasses org DB config and catalog. New projects default to `"chroma"` in `manifest.py`.

### 13.4 Hybrid / BM25 (Phase 2 follow-up — implemented)

- `Bm25SidecarBinding` (`src/local_rag/index/bm25_sidecar.py`) decouples BM25 from `VectorStoreManager`.
- `build_weighted_providers()` wires `BM25SparseProvider` to the sidecar binding, not `get_db()`.
- `PgVectorBm25Backend` / `QdrantBm25Backend` use `run_hybrid_search()` → `SearchOrchestrator` (backend-neutral dense+sparse fusion).
- `wipe_vector_index()` supports pgvector/qdrant via `wipe_collection()` on dense stores.
- `index_filter_from_request()` returns native `IndexFilter` via `build_index_filter()`.
- `sync_vectorstore_if_kb_rebuilt_externally()` reloads BM25 sidecar + orchestrator for non-Chroma backends.

### 13.5 BYOD pgvector requires org-scoped pool cache

Global singleton pool in `pgvector_pool.py` cannot serve per-org DSNs. Implementation uses pool cache keyed by catalog row id (see `vector_db_catalog_resolve.py` + updated `pgvector_pool.py`).

### 13.6 Corrections to §6.2 and §11

- §6.2 bug: Qdrant URL comes from `row.endpoint`, not `decrypt_vector_db_api_key()`.
- §11: `ChromaEngine` does **not** receive credentials at construction; it reads env via `chroma_client.py` (catalog injection required there).

### 13.7 Additional change surface

- `src/local_rag/db/vector_db_catalog_resolve.py` (runtime resolver)
- `src/local_rag/db/vector_db_catalog_store_async.py`
- `src/local_rag/ingest/incremental.py`, `incremental_stream.py`, `source_removal.py`
- `src/local_rag/vectorstore/cache.py` (catalog id in fingerprint)
- `api/services/vector_migration.py`
- `src/local_rag/db/pgvector_pool_async.py`
- `ui/src/components/vector-db/` (mirror `components/models/`)

---

*End of analysis.*
