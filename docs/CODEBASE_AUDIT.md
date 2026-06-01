# SmartD Codebase Audit Report

**Date:** 2026-06-01  
**Scope:** Full codebase — `api/`, `src/local_rag/`, `ui/src/`, `services/mcp_gateway/`, `apps/`, `tests/`  
**Method:** 5 parallel agents — API inventory, UI↔API wiring, kernel pipeline flows, dead code, multi-tenant security  

---

## Remediation status (2026-06-01)

Audit remediation plan applied in-repo. Summary:

| ID | Status | Notes |
|----|--------|-------|
| **C1** | **Fixed** | `HttpCrossEncoderReranker` implements `Reranker` protocol; API kernel uses model-server HTTP only (`build_reranker` / `build_embedding_provider`). |
| **H1** | **Fixed** | `POST /api/organizations` requires admin scope (`api/deps/admin.py`). |
| **H2** | **Fixed** | `GET /api/mcp/cursor-config` filters orgs by API key scope. |
| **H3** | **Fixed** | `buildApiHeaders` exported from `api-client.js`; project/workspace streams send `X-Org-Id`. Org-path `/api/organizations/{id}/query/stream` does not require the header (org in URL). |
| **M4** | **Fixed** | MCP `list_workspace_organizations` scoped to caller. |
| **M5** | **Fixed** | Warning when API key scope is unset on `/api/*`. |
| **M6** | **Fixed** | `mcp_host()` defaults to `127.0.0.1`; Docker Compose sets `MCP_HOST: 0.0.0.0` for the container. |
| **M8** | **Fixed** | Scoped key registry lookup scans all entries with `hmac.compare_digest`. |
| **M1-E** | **Fixed** | Storage profile catalog lives in `workspace.schema.STORAGE_PROFILE_CATALOG`. |
| **M2 / M3** | **Fixed** | `apply_project()` after library prompt saves and after structure node moves (tag sync). |
| **L1** | **Fixed** | `rebuild_bm25()` imports `config`. |
| **L3** | **Fixed** | Explorer query deps moved to `api/deps/workspace_explorer_query.py`. |
| **D3 / D4** | **Fixed** | Removed `mcp_server/test_mcp_proto.py`, `ingest/source_migrate.py`. |
| **U3** | **Fixed** | Platform canvas `connectState` reflects saved credentials. |
| **M1-A–D, F** | **Open** | Route→kernel extractions not started (architectural refactor backlog). |
| **M7** | **Open** | List orgs still returns empty for out-of-scope keys (not 403). |

### Model-server-only inference (API vs `docker/model-server`)

- **API / `local_rag` kernel:** ingest, Chroma, BM25 fusion, `HttpEmbeddingProvider` (`POST /embed`), `HttpCrossEncoderReranker` (`POST /rerank`). No in-process `sentence_transformers` / CrossEncoder in the API process.
- **model-server container:** sole host for PyTorch weights (`docker/model-server/app.py`).
- **Manifest:** embed/rerank `provider: model_server` (legacy `local` / `cloud` normalized at compile/load).
- **Removed env keys (API):** `RERANKER_LOAD_IN_4BIT`, `RERANKER_LOAD_IN_8BIT`, `RERANKER_QUANT_TYPE`, `RERANKER_DEVICE_MAP`, `LOCAL_RERANKER_BACKEND`, `RERANK_PROVIDER`, plugin rerank entry points.
- **Renamed:** `LOCAL_EMBEDDING_FAMILY` → `EMBEDDING_QUERY_FAMILY` (BGE query prefix on HTTP embed calls only).

---

## Table of Contents

1. [Critical Issues](#1-critical-issues)
2. [High Severity](#2-high-severity)
3. [Medium Severity](#3-medium-severity)
4. [Low / Minor](#4-low--minor)
5. [Dead Code & Legacy Cleanup](#5-dead-code--legacy-cleanup)
6. [Orphaned Endpoints (No UI)](#6-orphaned-endpoints-no-ui)
7. [Stubs & Unimplemented Features](#7-stubs--unimplemented-features)
8. [What Was Confirmed Correct](#8-what-was-confirmed-correct)
9. [Master Summary Table](#9-master-summary-table)

---

## 1. Critical Issues

### C1 — Reranker Is Silently Never Used — **REMEDIATED**

**Severity:** Critical — production-breaking silent degradation  
**Remediation:** `HttpCrossEncoderReranker` rewritten; plugin/cloud/local in-API rerank paths removed. See [Remediation status](#remediation-status-2026-06-01).  
**Files:**
- `src/local_rag/providers/reranker/http_cross_encoder.py:19` (wrong implementation)
- `src/local_rag/retrieval/__init__.py:180–186` (call site)
- `src/local_rag/contracts/reranker.py:14` (protocol definition)

**What is broken:**

`HttpCrossEncoderReranker.rerank()` has the wrong method signature. The implementation accepts:
```python
def rerank(self, query, documents: list[str], *, top_n: int) -> list[tuple[int, float]]:
```

But the `Reranker` protocol requires:
```python
def rerank(self, query, candidates: list[SearchResult], top_n, *, instruction, rerank_query) -> list[SearchResult]:
```

The call site at `retrieval/__init__.py:180–186` passes `list[SearchResult]` objects with `instruction=` and `rerank_query=` keyword arguments. This raises `TypeError` on every invocation. The `except Exception` block at line 188 silently catches this, logs a warning, and falls back to pure vector-score ordering.

**Consequence:** On any deployment where `RERANKER_SERVER_URL` is configured, the reranker **never fires**. Users believe they are getting reranked results but are getting vector-score-only results on every query. The rescue/fallback retrieval path (`retrieval/__init__.py:333–374`) has the same breakage.

**Fix:** Rewrite `HttpCrossEncoderReranker.rerank()` to:
1. Accept `(self, query, candidates: list[SearchResult], top_n, *, instruction="", rerank_query=None)`
2. Extract `.document` text strings from `candidates`
3. POST to the HTTP cross-encoder endpoint
4. Reconstruct and return `list[SearchResult]` sorted by the scored results

---

## 2. High Severity

### H1 — Any Tenant API Key Can Create Organizations — **REMEDIATED**

**Severity:** High — privilege escalation  
**File:** `api/routes/organizations.py:96–114`

`POST /api/organizations` (`create_organization_api`) has no `assert_caller_may_access_org` guard and no `_require_admin()` dependency. Any valid API key — including a tenant-scoped key with `scope = frozenset({"org-a"})` — can:
- Create a new organization entry in the workspace
- Trigger `provision_org_chroma` (creates a new Chroma tenant/database)

All other write operations on organizations (PATCH, DELETE, activate, start, stop) correctly call `assert_caller_may_access_org`. Only the creation endpoint is unguarded.

**Fix:** Add either `Depends(_require_admin)` (vendor-only creation) or `assert_caller_may_access_org(...)` (org-owner creation) to the `create_organization_api` handler.

---

### H2 — MCP Cursor Config Exposes All Org Connection Details — **REMEDIATED**

**Severity:** High — information disclosure across tenant boundaries  
**File:** `api/routes/mcp_config.py:14–17`

`GET /api/mcp/cursor-config` returns a `mcpServers` block containing connection URLs, org IDs, and auth information for **every org** in the workspace to any authenticated caller. There is no per-org scope filtering — a key scoped to `org-a` can retrieve connection details for `org-b`, `org-c`, etc.

**Fix:** Filter the returned org list using `get_request_api_key_scope()` — only include orgs that the caller's key is authorized to access.

---

### H3 — Streaming Calls Missing `X-Org-Id` (project/workspace only) — **REMEDIATED**

**Severity:** High — functional failure in org-scoped deployments  
**Nuance:** `/api/organizations/{orgId}/query/stream` does not need `X-Org-Id` (org is in the path). Project and workspace generate streams do.  
**Files:**
- `ui/src/studio/stream-generate.js:28` (root cause — raw `fetch()`)
- `ui/src/pages/QueryPage.jsx:190` (affected)
- `ui/src/pages/builder/OperateGeneratePreview.jsx:56` (affected)
- `ui/src/studio/workspace-api.js:47` (affected — `scopedGenerateStream`)

`stream-generate.js` uses raw `fetch()` instead of routing through `ui/src/lib/api-client.js`. As a result, the `X-Org-Id` header that `api-client.js` injects on every request is never added to streaming calls.

**Impact by endpoint:**

| Endpoint | Backend dependency | Impact |
|----------|-------------------|--------|
| `POST /api/workspace/generate/stream` | `resolve_authorized_org_id` reads `X-Org-Id` | **Fails auth** in multi-org deployments — `X-Org-Id` is required |
| `POST /api/projects/{id}/generate/stream` | `require_project_in_org` reads `X-Org-Id` | Fragile — may tolerate missing header for unscoped projects, but not in org-scoped mode |

**Fix:** Either inject `X-Org-Id` manually in `stream-generate.js` by reading from the same source as `api-client.js`, or refactor `stream-generate.js` to accept headers as a parameter and have callers pass the org header.

---

## 3. Medium Severity

### M1 — Six Route Handlers Violate "Delegate to Kernel" Architecture Rule

**Severity:** Medium — architectural violation; logic cannot be unit-tested or reused  
**Rule:** Route handlers in `api/routes/` must only validate inputs, call kernel/service functions, and return responses. No RAG, HTTP, or DB logic belongs in route files.

#### M1-A — `config.py` writes `.env` directly
**File:** `api/routes/config.py:118–168`

The `update_config` handler calls `dotenv_values()`, `set_key()`, and `os.environ[key] = value` directly to read and write the `.env` file. It also directly calls `vectorstore.load()` and `reranker.preload()` via private helpers defined in the same route file. This entire block is environment/persistence logic that belongs in a kernel config-write service.

#### M1-B — `rfp.py` implements inline document parsing
**File:** `api/routes/rfp.py:97–218`

A private `_parse_uploaded_file` function (and `_md = MarkItDown()` instance at line 45) is defined inside the route file. The `upload_and_fill` handler uses this to parse uploaded documents. Tempfile creation, MarkItDown instantiation, and the parsing loop all live in the route file. This parsing logic belongs in `src/local_rag/ingest/` or a dedicated service.

#### M1-C — `providers.py` contains all HTTP fetch logic
**File:** `api/routes/providers.py:103–151`

All provider-detection (`_detect_provider`) and HTTP fetch functions (`_fetch_openai_models`, `_fetch_ollama_models`, `_fetch_anthropic_models`, `_fetch_gemini_models`) are defined directly in the route file. `httpx` is imported and used inline. This logic belongs in a kernel `providers_client` module (one already exists at `src/local_rag/providers_client.py` — check whether it covers these cases before creating a new one).

#### M1-D — `admin_ops.py` contains inline BM25/Chroma orchestration
**File:** `api/routes/admin_ops.py:80–126`

The `rebuild_bm25_admin` handler directly creates a Chroma client, iterates over project IDs, calls `client.get_collection()`, resolves storage paths, and calls `rebuild_bm25_from_collection`. This entire orchestration loop is inline RAG logic that should live in a kernel admin service function.

#### M1-E — `workspace.py` returns hardcoded storage profiles dict
**File:** `api/routes/workspace.py:291–307`

`get_storage_profiles` returns a hardcoded inline dict. Notably, `STORAGE_PROFILES` is already imported from the kernel at line 47 of the same file but is not used for this endpoint. The handler should return `STORAGE_PROFILES` from the kernel import directly.

#### M1-F — `builder.py` defines `BLOCK_METADATA` as a route-file constant
**File:** `api/routes/builder.py:53–114`

A 60-line `BLOCK_METADATA` constant is defined at module level in the route file. This is domain catalog data that belongs in `src/local_rag/design/` (alongside other catalog data like `models_catalog.py`), not in a route file.

---

### M2 — Builder Writes Manifest Without Calling `apply_project()`

**Severity:** Medium — config drift risk  
**Files:** `api/routes/builder.py:327–337` and `api/routes/builder.py:359`

Two builder operations write to `kb.project.yaml` via `save_manifest()` directly, bypassing `apply_project()`:

| Handler | File:Line | What it writes | Risk |
|---------|-----------|----------------|------|
| `put_library_prompts` | `builder.py:327–337` | Mutates `manifest.generation` in-place, calls `save_manifest` | Prompt changes written to disk but not synced to runtime |
| `assign_library_prompt_template` | `builder.py:359` | Calls `save_library_design` + `save_prompt_file` | Same — no `apply_project()` |

The compile paths (`compile_all(design)`) also write manifests but do not call `apply_project()` — the caller must explicitly trigger the `/apply` endpoint. This is by design but undocumented and easy to miss.

**Fix:** After any `save_manifest()` call that modifies generation config, either call `apply_project(sync_process_runtime=True)` or document clearly that the caller must invoke `/apply` for changes to take effect at runtime.

---

### M3 — Node Move Does Not Reapply Project (Chroma Tenant Drift)

**Severity:** Medium — operational correctness  
**File:** `api/routes/workspace.py:254–268`

`POST /api/workspace/structure/nodes/{node_id}/move` moves a collection node to a different org subtree without calling `apply_project()`. If Chroma storage is org-partitioned (each org has its own Chroma tenant/database), moving a project node to a different org can leave the project's Chroma index pointing at the source org's tenant while the workspace manifest lists it under the destination org.

**Fix:** After a successful node move, call `apply_project()` on the affected project(s) with `sync_process_runtime=True` to repoint the index at the destination org's Chroma tenant.

---

### M4 — MCP `list_workspace_organizations` Tool Has No Scope Filter

**Severity:** Medium — cross-tenant information disclosure  
**File:** `services/mcp_gateway/server.py:147–160`

The `list_workspace_organizations` MCP tool returns all org display names and IDs to any API-key-authenticated MCP caller, regardless of the caller's org scope. An `org-a`-scoped key can enumerate the names and IDs of all other orgs in the deployment.

**Fix:** Filter the returned org list using the caller's validated scope from `McpOrgHeaderMiddleware` — only return orgs the caller is authorized for.

---

### M5 — `scope=None` Bypasses All Org Isolation Checks

**Severity:** Medium — all tenant boundaries inert when no keys are configured  
**File:** `src/local_rag/security/api_key_registry.py:124`

When no API keys are configured and `SMARTD_ALLOW_INSECURE_API=true` (dev mode), `get_request_api_key_scope()` returns `None`. The `assert_api_key_allows_org` function at line 124 returns immediately when `scope is None`, bypassing all tenant isolation checks — any caller can access any org's data.

This is acceptable for local development but the code path exists in production builds. `production_requires_api_key()` raises a 503 before requests are processed when `SMARTD_ALLOW_INSECURE_API` is not set in production, which mitigates this in correctly configured deployments. However, any misconfiguration (e.g., env var not propagated to a container) silently opens all org data.

**Fix (defense-in-depth):** Log a loud warning when `scope is None` is detected on a non-health request, even if the request is allowed through.

---

### M6 — MCP Gateway Binds `0.0.0.0` by Default

**Severity:** Medium — unintended network exposure  
**File:** `services/mcp_gateway/config.py:22`

`mcp_host()` returns `"0.0.0.0"` when `MCP_HOST` is not set. In Docker deployments without an explicit `MCP_HOST=127.0.0.1` environment variable, the MCP gateway binds on all network interfaces at port 8081, making it reachable from outside the container network.

**Fix:** Change the default to `"127.0.0.1"` in `config.py` and require operators to explicitly set `MCP_HOST=0.0.0.0` if external binding is intended. Update Docker Compose files accordingly.

---

### M7 — Org List Leaks Existence of Other Orgs

**Severity:** Medium — information disclosure  
**File:** `api/routes/organizations.py:34–92`

`GET /api/organizations` uses `_is_org_allowed()` which returns a filtered list rather than a 403 when a caller requests orgs outside their scope. A scoped key gets an empty list (not 403), which is ambiguous — the caller cannot distinguish "no orgs exist" from "you are not allowed to see any orgs." More importantly, the total list length and the filtered-out orgs' count are observable by comparing responses across keys with different scopes.

---

### M8 — Scoped API Key Registry Lookup Is Not Constant-Time

**Severity:** Medium — timing side-channel  
**File:** `src/local_rag/security/api_key_registry.py:90`

The single-key legacy path uses `hmac.compare_digest` (constant-time, correct). The scoped multi-key registry path uses `registry.get(provided)` — a Python dict lookup — which is not constant-time and can leak information about key existence/length via timing in high-throughput environments.

**Fix:** For the scoped registry, iterate all keys using `hmac.compare_digest` for comparison rather than a direct dict lookup, or use a separate hash-based index where the hash itself is constant-time derived.

---

### M9 — Qdrant Provider Has Broken Internal API Call

**Severity:** Medium — breaks if Qdrant is activated  
**File:** `src/local_rag/retrieval/providers/qdrant_hybrid.py:33`

`QdrantHybridProvider.search()` calls `client.embeddings.create(...)` at line 33. `embeddings.create` does not exist on `QdrantClient` — this is an OpenAI SDK pattern accidentally placed in the Qdrant client context. This raises `AttributeError` at runtime if the Qdrant backend is activated via `RETRIEVAL_PROVIDERS=qdrant-hybrid`.

Additionally, `qdrant-client` is not listed as a dependency in `pyproject.toml`. The `elasticsearch` package for `elastic_sparse.py` is similarly absent.

**Fix:** Replace the broken call with the correct Qdrant embedding approach. Add `qdrant-client` and `elasticsearch` as optional dependencies in `pyproject.toml` with appropriate extras (e.g., `[qdrant]`, `[elastic]`).

---

## 4. Low / Minor

### L1 — `rebuild_bm25()` Legacy Function Has `NameError`

**Severity:** Low — dead code bug, zero runtime impact  
**File:** `src/local_rag/ingest/bm25_rebuild.py:64`

The legacy `rebuild_bm25()` function (not `rebuild_bm25_after_ingest()`) uses the bare symbol `config` at line 64 via `config.active_bm25_path()`. The `config` module is only imported inside the sibling `rebuild_bm25_after_ingest()` function as a local import. At module level in `rebuild_bm25()`, `config` is an undefined name — calling this function raises `NameError: name 'config' is not defined`.

There are zero production callers of this function in `src/`, `api/`, or `apps/`. Only a direct test call would hit this. The active production path uses `rebuild_bm25_after_ingest()` which works correctly.

**Fix:** Either add `from local_rag import config` at the top of the file, or delete the dead `rebuild_bm25()` function.

---

### L2 — Unsalted SHA-256 for API Key Hashes

**Severity:** Low — compliance concern  
**File:** `src/local_rag/security/api_key_hash.py:8–10`

API keys are stored as unsalted SHA-256 hashes. For high-entropy randomly generated API keys (32+ characters), the practical risk of rainbow table attacks is low. However, unsalted hashing is non-standard for credentials storage and may fail compliance requirements (SOC 2, GDPR, PCI-DSS).

**Fix:** Use HMAC-SHA-256 with a server-side secret as the key, or use a KDF such as `hashlib.scrypt` / `bcrypt`. Since API keys are validated on every request, the performance cost of a slow KDF should be evaluated against a cache.

---

### L3 — `workspace_explorer_query.py` Is Misleadingly Named

**Severity:** Low — naming/discoverability  
**File:** `api/routes/workspace_explorer_query.py`

The `_query` suffix and location in `api/routes/` imply this is a route file with HTTP endpoints. It is actually a FastAPI `Depends` helper module that defines query parameter dependency functions (`explorer_list_query`, `explorer_facets_query`) used by `workspace.py`. It has no `router` object and is not registered in `main.py`.

**Fix:** Rename to `api/deps/workspace_explorer_deps.py` (alongside the existing `api/deps/` directory) to clarify its role.

---

## 5. Dead Code & Legacy Cleanup

### D1 — `core/` Top-Level Directory: Safe to Delete

**Verdict:** Dead — source files deleted, only `__pycache__` bytecode remains

The top-level `core/` directory contains no `.py` source files. It holds only CPython `__pycache__` bytecode for modules that were previously defined there before being migrated to `src/local_rag/`:

- `core/__pycache__/`: `config`, `db_crypto`, `formatters`, `llm`, `logger`, `query_expansion`, `reranker`, `retrieval`, `retrieval_audit`, `tool_output_sanitize`, `vectorstore`
- `core/inference/__pycache__/`: `cloud_gate`, `hf_offline`, `mcp_security`, `presets`
- `core/rerankers/__pycache__/`: `gemini`, `__init__`

Zero imports of `from core.` or `import core` exist anywhere in the project. All concepts have living counterparts in `src/local_rag/`. The bytecode directory is an artifact of a package refactor that was not followed by a `git clean`.

> **Note:** Do not confuse with `src/local_rag/core/` which is an active sub-package containing `app.py`, `config_builder.py`, `context.py`, etc.

**Action:** `git rm -rf core/` (or `Remove-Item -Recurse core/`)

---

### D2 — `ingestor/` Top-Level Directory: Safe to Delete

**Verdict:** Dead — source files deleted, only `__pycache__` bytecode remains

Same situation as `core/`. No `.py` source files. Only `__pycache__` bytecode for: `build_db`, `content_safety`, `ingest_one_file`, `parse_files`, `__init__`. Zero imports of `from ingestor` or `import ingestor` anywhere.

The active ingest implementation lives at `src/local_rag/ingest/`. The `ingestor/` directory is a renamed-package remnant.

**Action:** `git rm -rf ingestor/`

---

### D3 — `mcp_server/test_mcp_proto.py`: Dead Test

**Verdict:** Dead — tests the tombstone shim

`mcp_server/server.py` is an intentional tombstone that calls `sys.exit(1)` immediately with the message `"stdio MCP was removed. Start the HTTP gateway"`. It exists only to give a useful error to anyone still pointing at the old stdio entrypoint — this is valid UX.

`mcp_server/test_mcp_proto.py`, however, starts this tombstone via subprocess, sleeps 25 seconds, then sends JSON-RPC messages. Since the tombstone exits immediately, the test is broken by design. It tests the error path of a removed feature, not the actual MCP gateway at `services/mcp_gateway/`.

**Action:** Delete `mcp_server/test_mcp_proto.py`. Keep `mcp_server/server.py` (the tombstone) intentionally.

---

### D4 — `src/local_rag/ingest/source_migrate.py`: Orphaned Migration Helper

**Verdict:** Dead — zero callers anywhere

`source_migrate.py` contains `normalize_source_metadata()`, a one-time helper to normalize legacy `metadata.source` basenames to relative paths in Chroma collections. Grep confirms zero imports of this module in `api/`, `src/local_rag/`, `apps/`, `tests/`, or `cli/`. It is not referenced in any CLI entry point.

**Action:** Delete or move to an `archived/` directory if the migration may still be needed for old deployments.

---

### D5 — `core/rerankers/gemini` Bytecode: No Living Counterpart

The `core/rerankers/__pycache__/gemini` bytecode indicates a Gemini-backed reranker existed before the refactor. In the current `src/local_rag/rerankers/` package, there is only `__init__.py` (one-line docstring) and `registry.py` (returns `"local"` only). The Gemini reranker was either removed or not migrated.

This is informational — no action required beyond confirming that Gemini reranker support is intentionally absent.

---

## 6. Orphaned Endpoints (No UI Call)

The following backend endpoints exist and are functional but are never called from the UI. They are grouped by likely cause:

### Legacy Routes (Candidates for Removal)

These are flat (non-project-scoped) routes that predate the project-scoped API. The UI uses project-scoped equivalents.

| Method | Path | File | Notes |
|--------|------|------|-------|
| POST | `/api/search` | `routes/search.py:19` | Superseded by `POST /api/projects/{id}/search` |
| POST | `/api/generate` | `routes/generate.py:146` | Superseded by `POST /api/projects/{id}/generate` |
| POST | `/api/generate/stream` | `routes/generate.py:194` | Superseded by `POST /api/projects/{id}/generate/stream` |
| POST | `/api/rfp/fill` | `routes/rfp.py` | No UI for RFP fill flow |
| POST | `/api/rfp/upload` | `routes/rfp.py` | No UI for RFP upload flow |

### Missing UI Features (Backend Implemented, No UI Surface)

These endpoints are implemented and presumably intended to be surfaced in the UI but have no current UI entry point:

| Method | Path | File | Missing UI feature |
|--------|------|------|--------------------|
| GET | `/api/projects/archived` | `projects.py:126` | No archived projects panel |
| POST | `/api/projects/{id}/restore` | `projects.py:131` | No restore button |
| POST | `/api/projects/{id}/ingest/dry-run` | `project_ingest.py:231` | No dry-run mode in ingest UI |
| POST | `/api/projects/{id}/ingest/clean` | `project_ingest.py:272` | No "wipe index" button |
| POST | `/api/projects/{id}/ingest/reload` | `project_ingest.py:317` | No reload button |
| GET | `/api/projects/{id}/compatibility` | `projects.py:287` | Compatibility shown inline, dedicated endpoint unused |
| POST | `/api/projects/model-probe` | `projects.py:359` | No model probe flow in UI |
| GET | `/api/organizations/{id}/runtime-status` | `organizations.py:188` | Not polled (list includes inline status) |
| GET | `/api/organizations/{id}/projects` | `organizations.py:210` | Not used in UI |
| GET | `/api/organizations/{id}/stats` | `organizations.py:229` | No org stats panel |
| GET | `/api/organizations/{id}/kb-revision` | `organizations.py:237` | No revision display |
| GET | `/api/organizations/{id}/troubleshoot` | `organizations.py:247` | No org-level troubleshoot UI |
| GET | `/api/logs/tail` | `logs.py:100` | Not used (stream endpoint used instead) |
| POST | `/api/providers/models` | `providers.py` | No provider model picker in UI |
| GET | `/api/models/local/{model_id}/status` | `models.py:38` | No per-model status display |

### Backend Convenience Aliases (Intentionally Not in UI)

These exist for API consumers (MCP gateway, external integrations) and are not expected to be in the UI:

| Method | Path | Notes |
|--------|------|-------|
| POST | `/api/organizations/{id}/search` | Alias — UI uses `/query` directly |
| POST | `/api/organizations/{id}/generate` | Alias — UI uses `/query` |
| POST | `/api/organizations/{id}/generate/stream` | Alias — UI uses `/query/stream` |
| GET | `/api/health/live` | K8s liveness probe — not a UI concern |
| GET | `/api/health/ready` | K8s readiness probe — not a UI concern |
| GET | `/api/v1/health` | Versioned alias — not a UI concern |
| GET | `/api/v1/status` | Versioned alias — not a UI concern |
| GET/POST | `/api/admin/*` | Admin-only, not surfaced in product UI |

---

## 7. Stubs & Unimplemented Features

### U1 — RBAC Permissions Always Return `True`

**File:** `src/local_rag/workspace/permissions.py:1, 17–18`

The module docstring reads: *"RBAC post-MVP stub."* The `check_node_permission()` function always returns `True` regardless of the `permissions` field on a `StructureNode`. The `permissions` field is persisted to the workspace DB but never enforced.

This means all authenticated callers have full access to all workspace structure nodes regardless of any permission assignments. Post-MVP RBAC work needs to replace the stub with real enforcement.

---

### U2 — Qdrant and Elasticsearch Providers Are Placeholder Stubs

**Files:**
- `src/local_rag/retrieval/providers/qdrant_hybrid.py` (module docstring: "Gap 3 Phase 2 option A")
- `src/local_rag/retrieval/providers/elastic_sparse.py` (module docstring: "Gap 3 Phase 2 option B")
- `src/local_rag/index/registry.py::QdrantBackend` (class docstring: "Placeholder until Qdrant IndexBackend is implemented")

These providers are always instantiated in `providers/registry.py` but only activate when `RETRIEVAL_PROVIDERS` env var includes `qdrant-hybrid` or `elastic-sparse`. Neither `qdrant-client` nor `elasticsearch` package is in `pyproject.toml`. `QdrantBackend` in the index registry raises `RuntimeError("Qdrant backend is not available in this release.")` on any real call.

Status: Intentional scaffolding for future work. Not bugs, but must be tracked.

---

### U3 — Platform Canvas "Connect" Step Hardcoded as Incomplete

**File:** `ui/src/pages/builder/canvas/PlatformCanvas.jsx:434`

```jsx
connectState: 'todo'
```

The "Connect" step in the platform setup guide strip is hardcoded to the `'todo'` (not-done) state and is never promoted to `'done'` regardless of how many org connections are configured. Users see a perpetually incomplete setup guide.

---

## 8. What Was Confirmed Correct

The following areas were audited and found to be correctly implemented:

### Ingest Pipeline — Fully Wired
- Full chain: upload → parse → chunk → embed (`ProviderBackedEmbeddingFunction` + `HttpEmbeddingProvider`) → Chroma `collection_add_batch` → `rebuild_bm25_after_ingest`
- BM25 is **always rebuilt** after every successful ingest. On cancel, BM25 is rebuilt for already-committed chunks.
- No broken imports in the ingest chain.
- Ingest worker (Redis queue path) and in-process thread path both converge correctly on `IngestPipeline`.

### Retrieval / Hybrid Search — Correctly Fused
- `SearchOrchestrator` collects hits from all configured providers (Chroma dense + BM25 sparse), fuses them with weighted RRF (`index/fusion.py`)
- BM25 gracefully skips (contributes empty list) when not ready — dense-only ranking happens automatically without breaking fusion
- Reranker is optional and correctly falls back when not configured (broken only when configured — see C1)

### Runtime Lifecycle — Correct
- `kb.project.yaml` is the manifest source of truth throughout. All runtime config derives from `manifest_to_env_updates(manifest)` → `RuntimeSnapshot.from_manifest`. No side-channel config writes found.
- `validate_project()` is called before `apply_project()` at `loader.py:292`. Hard-blocking validation failures return before any write. Index-conflict codes trigger wipe-and-reapply correctly.
- Running registry uses `threading.RLock()` with double-checked locking on start. Stop correctly pops and evicts.

### Org Isolation on Query Routes — Correct (when keys are configured)
- `org_query.py` → `request_scope.py:26–46` → `project_ids_for_org(org_id)` → Chroma `where` filter. No cross-org data leakage path found through search/generate routes.
- `require_project_in_org` enforces `assert_project_in_org(project_id, org_id)` via workspace membership lookup before any query.

### Admin Privilege Separation — Correct
- `admin_ops.py` and `admin_keys.py` both use `Depends(_require_admin)` which checks `"*" in scope`. Tenant keys (`scope = frozenset({"org-a"})`) cannot pass this check.

### Bench UI — Fully Removed
- `ui/src/bench/` directory: does not exist
- `ui/bench.html`: does not exist
- No JS/JSX file imports any bench component
- `vite.config.js` build input is product-only: `{ product: resolve(__dirname, 'index.html') }`

### UI → API Wiring — Zero Broken Calls
Every API path called from the UI matches an existing backend route. No 404-prone calls found. All 80+ UI API functions point to valid endpoints.

### API Key Middleware Coverage — Correct
`ApiKeyMiddleware` is applied globally via `app.add_middleware()` in `src/local_rag/adapters/fastapi/factory.py:68–84`. Exempt paths (health, metrics, docs in dev-only) are explicitly listed. All `/api/*` routes outside the exempt list require a valid API key.

---

## 9. Master Summary Table

| ID | Severity | Category | Issue | File | Action |
|----|----------|----------|-------|------|--------|
| C1 | **Critical** | Retrieval | Reranker never fires — wrong method signature | `providers/reranker/http_cross_encoder.py:19` | Fix signature + return type |
| H1 | **High** | Security | Any tenant key can create orgs — no scope guard | `routes/organizations.py:96` | Add `_require_admin` or scope check |
| H2 | **High** | Security | MCP cursor config leaks all org connection details | `routes/mcp_config.py:14` | Filter by caller scope |
| H3 | **High** | UI/API | Streaming calls never send `X-Org-Id` — org auth fails | `studio/stream-generate.js:28` | Inject header via `api-client.js` |
| M1-A | Medium | Architecture | `config.py` writes `.env` directly in route handler | `routes/config.py:118` | Move to kernel service |
| M1-B | Medium | Architecture | `rfp.py` implements inline document parsing in route | `routes/rfp.py:165` | Move to `src/local_rag/ingest/` |
| M1-C | Medium | Architecture | `providers.py` contains all HTTP fetch logic inline | `routes/providers.py:103` | Move to `providers_client` kernel module |
| M1-D | Medium | Architecture | `admin_ops.py` contains inline BM25/Chroma orchestration | `routes/admin_ops.py:80` | Move to kernel admin service |
| M1-E | Medium | Architecture | `workspace.py` hardcoded storage profiles dict (imports but ignores kernel constant) | `routes/workspace.py:291` | Use `STORAGE_PROFILES` from kernel import |
| M1-F | Medium | Architecture | `builder.py` defines `BLOCK_METADATA` in route file | `routes/builder.py:53` | Move to `src/local_rag/design/` |
| M2 | Medium | Architecture | Builder writes manifest via `save_manifest()` bypassing `apply_project()` | `routes/builder.py:327,359` | Call `apply_project()` after save |
| M3 | Medium | Architecture | Node move skips `apply_project()` — Chroma tenant drift | `routes/workspace.py:254` | Call `apply_project()` after move |
| M4 | Medium | Security | MCP `list_workspace_organizations` has no scope filter | `mcp_gateway/server.py:147` | Filter by caller scope |
| M5 | Medium | Security | `scope=None` bypasses all org isolation checks | `security/api_key_registry.py:124` | Add warning log; block in production guard |
| M6 | Medium | Infra | MCP gateway binds `0.0.0.0` by default | `mcp_gateway/config.py:22` | Default to `127.0.0.1` |
| M7 | Medium | Security | Org list returns empty instead of 403 (count disclosure) | `routes/organizations.py:34` | Return 403 for out-of-scope callers |
| M8 | Medium | Security | Scoped API key registry lookup is not constant-time | `security/api_key_registry.py:90` | Use `hmac.compare_digest` in lookup |
| M9 | Medium | Backend | Qdrant provider calls non-existent `client.embeddings.create` | `providers/qdrant_hybrid.py:33` | Fix API call; add `qdrant-client` to deps |
| L1 | Low | Dead code | `rebuild_bm25()` legacy function has `NameError` on `config` | `ingest/bm25_rebuild.py:64` | Delete or fix import |
| L2 | Low | Security | Unsalted SHA-256 for API key hashes | `security/api_key_hash.py:8` | Use HMAC or KDF with salt |
| L3 | Low | Naming | `workspace_explorer_query.py` misleadingly named as a route file | `api/routes/` | Rename to `api/deps/` |
| D1 | Cleanup | Dead code | `core/` directory: only `__pycache__`, no sources, zero imports | Top-level `core/` | `git rm -rf core/` |
| D2 | Cleanup | Dead code | `ingestor/` directory: only `__pycache__`, no sources, zero imports | Top-level `ingestor/` | `git rm -rf ingestor/` |
| D3 | Cleanup | Dead code | `mcp_server/test_mcp_proto.py` tests a tombstone shim | `mcp_server/test_mcp_proto.py` | Delete test file |
| D4 | Cleanup | Dead code | `source_migrate.py` has zero callers anywhere | `ingest/source_migrate.py` | Delete or archive |
| U1 | Stub | Unimplemented | RBAC `permissions.py` always returns `True` | `workspace/permissions.py` | Implement post-MVP RBAC |
| U2 | Stub | Unimplemented | Qdrant + Elastic providers missing package deps | `providers/qdrant_hybrid.py` | Add optional deps to `pyproject.toml` |
| U3 | Stub | Unimplemented | Canvas "Connect" step hardcoded `'todo'` — never resolves | `PlatformCanvas.jsx:434` | Wire to actual connection state |

---

*Generated by 5 parallel analysis agents on 2026-06-01. Trust code over this document — verify findings before acting on them.*