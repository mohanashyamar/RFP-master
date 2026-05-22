# SmartD — Framework vs Product Vision: Gap Analysis

**Date:** 2026-05-20  
**Scope:** Does the current `local_rag` framework fulfill the SmartD MVP product vision?  
**Verdict up front:** The framework covers the retrieval and config core well. **Kernel + API MVP blockers addressed 2026-05-20** (see §3 status notes). Remaining work is mostly product UI wiring and full providers layer (vector store / parsers). The SaaS path has three architectural risks that must not be closed off now.

---

## 1. Executive Summary

| Dimension | Status | Blocks MVP |
|-----------|--------|-----------|
| Hybrid retrieval (dense + BM25 + RRF + rerank) | ✅ Complete | — |
| Per-collection isolated pipeline config | ✅ Complete | — |
| Design compiler (design → manifest) | ✅ Complete | — |
| Free-tree workspace hierarchy | ✅ Complete | — |
| Prompt template system | ✅ Complete | — |
| Frozen config + lifecycle management | ✅ Complete | — |
| Contracts / extension points skeleton | ✅ Structural | — |
| Multi-collection isolation (simultaneous) | ✅ Complete | — |
| **Scoped search — API routes** | ✅ `POST /api/workspace/search` | — |
| **Model management (local folder)** | ✅ Scaffold + load path + startup check | — |
| **Per-collection LLM config propagation** | ✅ `manifest_to_env_updates()` | — |
| **Retrieval-only mode (no LLM)** | ✅ `GenerationPipeline` | — |
| **Credential encryption** | ✅ `db_crypto` + scoped store | — |
| **Cloud provider dispatch wiring** | ✅ Rerank via `providers/factory` | — |
| **Providers layer (embedding / vector store)** | ⚠️ Embedding + cloud rerank; Chroma/BM25 parsers deferred | Partial |
| Health probe unified | ✅ `RAGApp.health()` + `/api/health` | — |
| MCP per-collection support | ⚠️ Skeleton | No |
| apply_config_to_module DeprecationWarning bug | ✅ `vars(config_mod)` write | — |
| Parser plugin split | ⚠️ Not started | No |

---

## 2. What the Framework Gets Right

### 2.1 Hybrid Retrieval Core

ChromaDB dense + BM25 sparse + Reciprocal Rank Fusion + CrossEncoder reranker is fully implemented and working. The query expansion system (`smart`, `full`, `minimal`, `hyde` modes) is wired in. Confidence gating and rescue mode exist. This is the most critical piece of the product vision and it is solid.

### 2.2 Per-Collection Isolated Pipeline Config

`ProjectManifest` (`src/local_rag/project/manifest.py`) carries all the right fields: embedding model, chunking settings (chunk_size, overlap, min_chars), retrieval settings (variant_mode, rerank model/provider), generation settings (provider, model, temperature, max_tokens, enabled flag), and prompt templates. The manifest compile → runtime manifest → `manifest_to_env_updates()` → `reload_runtime_config()` chain works. Each collection is genuinely independent.

The `get_db()` function in `vectorstore.py` uses a snapshot cache keyed by `(VECTOR_DB_PATH, COLLECTION_NAME, EMBEDDING_MODEL)` — this means two collections with different embedding models can coexist in the same process with separate `VectorStoreManager` instances.

### 2.3 Design Compiler

`compile_platform()` and `compile_library()` in `src/local_rag/design/compiler.py` perform the full round-trip: `platform.design.yaml` + `library.design.yaml` → `workspace.yaml` + `kb.project.yaml`. This is the Builder's compile step. It works.

### 2.4 Free-Tree Workspace Hierarchy

The workspace schema supports arbitrary depth under Organization. Collections can live directly under org or nested N levels deep. `validate_workspace_tree()` enforces only the two product rules: org is root, only collections hold documents. Flexible structure mode is wired.

### 2.5 Prompt Template System

`TemplateRegistry` in `src/local_rag/generation/template_registry.py` loads built-in YAML templates and user-defined workspace templates. `resolve_generation_prompts()` resolves template by ID, with inline override support. `rfp-response.yaml` and `general-qa.yaml` exist as named templates. No hardcoded prompts remain in the retrieval or generation paths.

### 2.6 Config and Lifecycle

`RAGConfig` is frozen. `bootstrap_runtime()` is the single startup entry point — no import side effects. `RAGApp` provides lifecycle (`startup()`, `shutdown()`, `health()`). The config shim (`apply_config_to_module`) wires the frozen config back into the legacy `config.*` reads that still exist in the codebase. This is working.

---

## 3. Gaps That Block the MVP

### Gap 1 — Scoped Search API ✅ Resolved

**Status:** `POST /api/workspace/search` in `api/routes/workspace.py` calls `execute_scoped_search()` with `scope_node_id` in the request body (not path-param style). Kernel: `src/local_rag/workspace/scoped_search.py`. **Product UI:** `StudioTryConnect.jsx` can call workspace search; main **Libraries → Operate** flow still uses per-project test-search unless scoped UI is enabled.

---

### Gap 2 — Local Model Folder ✅ Resolved (kernel)

**Implemented:** `models/local/` scaffold + README; `effective_embedding_model()` / `effective_reranker_model()` wired in `vectorstore._load_unlocked()` and `reranker._preload_cross_encoder_reranker()`; `RAGApp.startup()` calls `ensure_local_models()` (`SMARTD_AUTO_DOWNLOAD_MODELS=1` optional); catalog entries include `installed` / `local_path`; `POST /api/models/download` and model status in `RAGApp.health()`. Models are not bundled in git — download once while online.

---

### Gap 3 — Per-Collection LLM Config ✅ Resolved

**Implemented:** `manifest_to_env_updates()` emits `LLM_PROVIDER`, `LLM_MODEL`, `LLM_TEMPERATURE`, plus `EMBEDDING_PROVIDER` / `RERANK_PROVIDER` and optional `retrieval.confidence_threshold` / `retrieval.top_k` overrides after profile tuning.

---

### Gap 4 — Retrieval-Only Mode ✅ Resolved

**Implemented:** `GenerationPipeline.retrieve_and_generate()` returns `answer=None` with populated `outcome` when `generation.enabled` is false; `POST /api/generate` returns ranked chunks with `answer: null`.

---

### Gap 5 — Credential Encryption ✅ Resolved

**Implemented:** `design/credentials.py` encrypts `api_key` via `db_crypto` when `RFP_DB_ENCRYPTION_KEY` (or `SMARTD_CREDENTIAL_KEY`) is set; legacy plaintext entries decrypt on read; optional `scope` parameter on upsert/get/list for SaaS prep.

---

### Gap 6 — Cloud Rerank Dispatch ✅ Resolved (partial embed)

**Implemented:** `providers/factory.build_reranker()` selects `CrossEncoderReranker`, `CloudTIRReranker`, `CloudGeminiReranker`, or `CloudJinaReranker` from manifest + `RERANK_PROVIDER`. **Remaining:** cloud embedding hot path still uses config-module TIR/Gemini wiring in vectorstore; `SentenceTransformersEmbedding` provider exists for future Chroma DI.

---

### Gap 7 — Providers Layer ⚠️ In progress

**Added:** `providers/embedding/sentence_transformers.py`, cloud rerank wrappers, `providers/factory.py`. **Still deferred:** `providers/vector_store/chroma.py`, `providers/sparse_index/bm25.py`, `providers/parsers/*`, cloud `EmbeddingProvider` wrappers, `providers/llm/anthropic.py`.

---

## 4. Gaps That Limit MVP Quality

### Gap 8 — Health Probe ✅ Resolved

**Implemented:** `RAGApp.health()` reports `vector_store`, `reranker`, `llm` (configured or retrieval-only), and `models` install status; `GET /api/health` merges kernel health with `vectorstore.status()`.

---

### Gap 9 — MCP Server Is Per-Process, Not Per-Collection

The product vision allows querying any collection through MCP. `create_mcp_server()` takes a single optional `RetrievalEngine`. To query multiple collections from Claude, a user would need multiple MCP server instances — one per collection.

**Fix required (post-MVP acceptable):** A single MCP server with a `collection_id` parameter in the search tool that routes to the right engine. Requires `RAGApp.context` to support multi-collection lookup.

---

### Gap 10 — apply_config_to_module DeprecationWarning ✅ Resolved

**Implemented:** `apply_config_to_module` writes via `vars(config_mod)[key] = lookup[key]` in `src/local_rag/core/config_builder.py`.

---

### Gap 11 — Parser Plugin Split Not Done

`parse_files.py` is still a monolith with a `SUPPORTED_EXTENSIONS` dict. Adding a new document format requires editing this file. The `@register_parser` decorator exists. `entry_points` section for `local_rag.parsers` is absent from `pyproject.toml`. The plugin system's primary use case is not exercisable.

**Fix:** Split `parse_files.py` into `providers/parsers/{pdf,docx,excel,text,markdown}.py`, each implementing `DocumentParser` Protocol, registered via `pyproject.toml` entry_points.

---

## 5. Architectural Risks for the SaaS Path

The product vision explicitly states: "Architecture decisions in the MVP should not close off the path to SaaS."

These three patterns need to be resolved before the SaaS phase, not during it.

### Risk 1 — Module-Level Singleton Blocks Multi-Tenancy

`vectorstore.py` line ~380: `db = VectorStoreManager()` — one instance per process. The `_manager_cache` keyed by snapshot softens this for workspace scoped search, but the module-level `db` is the default for all paths that don't explicitly build a scoped context.

In a SaaS world with 50 tenants hitting the same server, each tenant's `VectorStoreManager` must be fully isolated — different Chroma paths, different BM25 indexes, different embedding model instances. The current architecture requires one process per tenant or the snapshot-cache pattern extended to all paths.

**Recommended now:** Document this as a known limitation. When providers layer is complete (`ChromaVectorStore` fully extracted), the module-level `db` singleton becomes the last remaining blocker and can be removed.

---

### Risk 2 — One Active Manifest Per Process

`runtime_config/state.py` holds `_active_manifest` as a module global. Only one manifest can be "active" at any time. Per-request manifests (contextvars) work for isolated async requests, but the global is mutated on project switch.

In SaaS, every request from a different tenant carries a different manifest. The contextvar pattern (`_request_manifest`) is the right direction — but it must be the only path, not a fallback. The global `_active_manifest` must become contextvar-only.

**Recommended now:** Do not add new code that reads `get_active_manifest()` without passing a `ctx`. Make the global `_active_manifest` write path emit a DeprecationWarning now so all callsites are found before SaaS work begins.

---

### Risk 3 — Credential Store Is Not Tenant-Scoped

`design/credentials.py` uses scoped buckets in `credentials.json` (`scope` parameter, default `"default"`). **Remaining for SaaS:** per-tenant file paths or DB backing store — scope field is ready but storage is still one file per installation.

---

## 6. Improvements Beyond Gaps

These are not gaps — the vision does not require them — but they would materially improve the framework's quality and maintainability.

### Improvement 1 — RAGContext Missing Fields

Current `RAGContext` fields: `config`, `index_backend`, `reranker`, `llm`, `manifest`.

Missing: `query_expander`, `formatter`, `parsers`, `enrichers`. These four components still use globals or hardcoded paths. Adding them to `RAGContext` completes the DI surface and makes the framework testable end-to-end with mock implementations.

---

### Improvement 2 — `__getattr__` Is Dead Code for Existing Keys

`config.py`'s `__getattr__` only fires when a name is absent from `__dict__`. All 57 runtime config keys have module-level declarations, so they're always in `__dict__`. The `__getattr__` is only useful for future new keys added to `RUNTIME_CONFIG_KEYS` without a module-level declaration. This should be documented — otherwise a developer will write a test that "proves" `__getattr__` works and be confused when it doesn't fire for existing keys.

---

### Improvement 3 — Two LLM Config Paths Coexist

`GenerationPipeline` uses `generation_llm_env()` context manager to set `LLM_PROVIDER`/`LLM_MODEL` at call time. The DI path uses `RAGContext.llm: LLMClient`. These two paths are parallel and will diverge. When Gap 3 is fixed (LLM config in `manifest_to_env_updates()`), the context manager approach should be deprecated in favour of the DI path exclusively.

---

### Improvement 4 — Observability Is Absent

The post-MVP roadmap lists a trace viewer but the kernel has no span/trace primitives at all. Adding structured trace collection to `RetrievalEngine.search()` and `GenerationPipeline.retrieve_and_generate()` now — even if the viewer is post-MVP — means trace data accumulates from day one and the viewer has data to show on launch. A minimal `TraceSpan(component, elapsed_ms, metadata)` dataclass stored per-request is sufficient.

---

## 7. Priority Order for MVP

**Do these before any UI work:**

| # | Task | Effort | Unblocks |
|---|------|--------|---------|
| 1 | Fix `apply_config_to_module` one-liner (`vars()`) | 5 min | Clean logs |
| 2 | Add `LLM_PROVIDER`/`LLM_MODEL` to `manifest_to_env_updates()` | 30 min | Per-collection LLM config |
| 3 | Add retrieval-only mode to `GenerationPipeline` | 2 hrs | Collections without LLM |
| 4 | Encrypt credentials in `design/credentials.py` using `db_crypto` | 1 day | Security baseline |
| 5 | Create `providers/embedding/sentence_transformers.py`, wire into `RAGContextBuilder` | 1 day | Embedding DI works end-to-end |
| 6 | Create `models/local/` structure; wire `resolve_model_reference()` into vectorstore load | 1 day | Offline model loading works |
| 7 | Add startup model download check to `RAGApp.startup()` | 2 hrs | First-run UX |
| 8 | Add `/api/workspace/{scope_id}/search` route calling `execute_scoped_search()` | 1 day | Scoped search in product UI |
| 9 | Wire cloud provider dispatch in `RAGContextBuilder.from_config()` | 2 days | Cloud embeddings / rerankers selectable |
| 10 | Add LLM health check to `RAGApp.health()`; route calls kernel health | 2 hrs | Unified health |

**Do these after MVP ships, before SaaS work starts:**

| # | Task |
|---|------|
| 11 | Complete providers/ layer (vector_store/chroma.py, sparse_index/bm25.py, cloud wrappers) |
| 12 | Split `parse_files.py` → `providers/parsers/*.py` + entry_points |
| 13 | Add `query_expander`, `formatter`, `parsers`, `enrichers` to `RAGContext` |
| 14 | Make `_active_manifest` contextvar-only (remove module global) |
| 15 | Add `tenant_id` parameter to credential store |
| 16 | Add span-level trace collection to retrieval and generation pipelines |
