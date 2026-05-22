# SmartD / `local_rag` — Full Codebase Deep Analysis

> **Document purpose:** Ground-truth analysis of what exists, what is broken, what is incomplete,  
> and what should be added to the `local_rag` framework to fully deliver the SmartD MVP.  
> Every finding is derived from reading the actual code — no assumptions.  
> Last updated: 2026-05-20  
> **Execution tracker (verify each ID before fixing):** [FRAMEWORK_IMPLEMENTATION.md](./FRAMEWORK_IMPLEMENTATION.md) · Agent protocol: [AGENTS.md](../AGENTS.md)  
> **Cross-cutting bugs (api/apps/security):** [IMPROVEMENT_PLAN.md](./IMPROVEMENT_PLAN.md) · [IMPROVEMENT_IMPLEMENTATION.md](./IMPROVEMENT_IMPLEMENTATION.md)

---

## Table of Contents

1. [What Exists Today — Accurate State](#1-what-exists-today--accurate-state)
2. [Critical Broken Code — Fix These First](#2-critical-broken-code--fix-these-first)
3. [Incomplete Implementations — Partially Built](#3-incomplete-implementations--partially-built)
4. [Framework Kernel Gaps — Vision vs Reality](#4-framework-kernel-gaps--vision-vs-reality)
5. [What to Add Next — Prioritized Backlog](#5-what-to-add-next--prioritized-backlog)
6. [UI Gaps — Product Surface](#6-ui-gaps--product-surface)
7. [Post-MVP Alignment — Phases 3–7](#7-post-mvp-alignment--phases-37)
8. [Structural / Technical Debt](#8-structural--technical-debt)

---

## 1. What Exists Today — Accurate State

This section records what IS built and working, layer by layer.

### 1.1 Framework Kernel (`src/local_rag/`)

| Module | What It Does | Status |
|--------|-------------|--------|
| `engine.py` — `RetrievalEngine` | Public lifecycle API: `bootstrap()`, `search()`, `format_context()`, `status()`, `shutdown()` | ✅ Works |
| `retrieval.py` — `execute_retrieval()` | Full pipeline: expand → hybrid search → rerank → confidence gate → rescue | ✅ Works |
| `vectorstore.py` — `VectorStoreManager` | Chroma dense + BM25 sparse + RRF fusion, per-snapshot cache | ✅ Works |
| `reranker.py` — CrossEncoder | Local BAAI/bge-reranker-base via sigmoid-normalized logits | ✅ Works |
| `query_expansion.py` — `expand_query()` | Local synonym + focus-phrase expansion; 4 modes (minimal/smart/full/hyde) | ✅ Works |
| `llm.py` — `generate_async()` | OpenAI-compat + Anthropic native; sync and async; complete_task for tools | ✅ Works |
| `ingest/build_db.py` — `build_database()` | Parse → chunk → embed → Chroma + BM25; incremental diff by content_hash | ✅ Works |
| `ingest/parse_files.py` — `parse_file()` | PDF (pdfplumber+prose), Excel (openpyxl), CSV, DOCX, PPTX, TXT, MD, HTML | ✅ Works |
| `ingest/incremental.py` | Content-hash diff against existing Chroma collection | ✅ Works |
| `ingest/content_safety.py` | Zero-width chars, bidi overrides, instruction-injection detection (OWASP LLM08) | ✅ Works |
| `ingest/doc_enricher.py` | LLM-powered per-doc metadata tagging at ingest (opt-in) | ✅ Works |
| `index/fusion.py` | Weighted RRF merge of dense + sparse results | ✅ Works |
| `index/parent_child.py` | Small-chunk indexing, full-section returned at retrieval | ✅ Works |
| `index/bm25_store.py` | BM25 persist (pickle+JSON+HMAC), rebuild from Chroma | ✅ Works |
| `generation/pipeline.py` — `GenerationPipeline` | retrieve → format → LLM generate; per-manifest context | ✅ Works |
| `generation/template_registry.py` — `TemplateRegistry` | YAML template catalog; built-in `general-qa` + `rfp-response`; user dir | ✅ Works |
| `design/compiler.py` | `PlatformDesign` + `LibraryDesign` → `workspace.yaml` + `kb.project.yaml` | ✅ Works |
| `workspace/scoped_search.py` | Fan-out search across multiple collections under a scope node | ✅ Works |
| `compatibility/` layer | Dimension mismatch, stack switch, chunk size, reranker pairing checks | ✅ Works |
| `runtime_config/` | 6-layer merge (defaults→profile→env→manifest→snapshot), contextvar per-request | ✅ Works |
| `plugins/registry.py` + `discovery.py` | Entry-point discovery for parsers + backends | ⚠️ Partial |
| `contracts/` — 10 Protocol definitions | `ChunkEnricher`, `ContextFormatter`, `DocumentParser`, `EmbeddingProvider`, `LLMClient`, `QueryExpander`, `Reranker`, `SparseIndex`, `VectorStore`, `TextChunker` | ✅ Defined |
| `core/app.py` — `RAGApp` | Lifecycle controller with 8 hook slots | ⚠️ Hooks unfired |
| `db_crypto.py` | AES-256-GCM for document text at rest | ✅ Works |
| `retrieval_audit.py` | JSONL audit log with query SHA-256, opt-in | ✅ Works |
| `tool_output_sanitize.py` | MCP output sanitization (OWASP MCP §12) | ✅ Works (MCP only) |
| `models/` | HF downloader, local registry, path resolver, startup checker | ✅ Works |
| `cloud/gate.py` | Local/cloud stack enforcement | ✅ Works |
| `providers/factory.py` | Wires `SentenceTransformersEmbedding` + `CrossEncoderReranker` from manifest | ✅ Works |

### 1.2 API Layer (`api/`)

| Route | What It Does | Status |
|-------|-------------|--------|
| `GET /api/health`, `GET /api/status` | Vectorstore + model readiness | ✅ |
| `POST /api/search` | Pure retrieval, 6-filter metadata | ✅ |
| `POST /api/generate` | Retrieval + LLM synthesis | ✅ |
| `POST /api/generate/stream` | SSE endpoint — **NOT real streaming** | ⚠️ Fake |
| `POST /api/ingest/*` | Upload, start, job poll, file list, delete, clean, reload | ✅ |
| `GET/POST/PATCH/DELETE /api/projects/*` | Full CRUD + apply + test-search + export + duplicate + connector + troubleshoot | ✅ |
| `GET /api/workspace/structure` | Org tree read | ✅ |
| `POST /api/workspace/search` | Scoped fan-out search | ✅ |
| `GET/PUT /api/config` | `.env` read/write with hot-reload | ✅ |
| `GET/PUT /api/builder/*` | Platform + library design CRUD, compile, prompts, credentials, model listing | ✅ |
| `GET /api/logs/stream` | SSE live log stream | ✅ |
| `GET /api/models/local`, `POST /api/models/download` | Local HF model management | ✅ |
| `GET /api/prompt-templates`, `POST`, `DELETE` | Template CRUD | ✅ |
| `POST /api/rfp/fill` | Batch retrieval for questions (context-only, no LLM synthesis) | ✅ |
| `POST /api/providers/models` | Live model listing from provider APIs | ✅ |

### 1.3 UI (`ui/src/`)

| Surface | What It Does | Status |
|---------|-------------|--------|
| `ProductApp` (port 3000) | Platform Builder + Libraries Hub | ✅ |
| Platform Builder canvas | React Flow; 5 blocks; design save/compile | ✅ |
| Library Pipeline canvas | 6 blocks; per-collection config | ✅ |
| `BenchApp` (port 3001) | Settings, KB, ModelLab, Search, Benchmark, Dashboard | ✅ |
| `LogPanel` | SSE live logs with level filter, project/phase filter, auto-scroll | ✅ |
| `InferenceStackContext` | Global config + cloud/local detection | ✅ |
| `KnowledgeBase` | Upload, ingest trigger, file list, wipe | ✅ |
| `Search` | Retrieval + generation, 6 metadata filters | ✅ |
| `Settings` | Config R/W, Gemini model listing, restart | ✅ |
| `Benchmark` | Latency harness, profiles, CSV/JSON export | ✅ |

### 1.4 Apps (`apps/`)

| App | Status |
|-----|--------|
| `apps/rfp/mcp_server.py` — 3 MCP tools (search, reload, status) | ✅ Works |
| `apps/rfp/synonyms.py` — RFP domain synonyms (~17 entries) | ✅ Works, thin |
| `templates/app/` — scaffold template for `export_to_app` | ⚠️ Broken placeholder |

---

## 2. Critical Broken Code — Fix These First

These are functional bugs or completely dead code that ship in the current codebase.

---

### B1 — `pyproject.toml` version is `0.1.0`, code declares `0.2.0`

**Files:** `pyproject.toml:6`, `src/local_rag/__init__.py:36`

`pyproject.toml` has `version = "0.1.0"`. The module and `CHANGELOG.md` both say `0.2.0`. `pip show local-rag` will report 0.1.0; `local_rag.__version__` reports 0.2.0. Breaks any version pinning.

**Fix:** Change `version = "0.1.0"` → `version = "0.2.0"` in `pyproject.toml`.

---

### B2 — `OpenAICompatLLM.complete()` silently drops `system` prompt and `max_tokens`

**File:** `src/local_rag/providers/llm/openai_compat.py:11-13`

```python
def complete(self, *, system, user, max_tokens):
    del system, max_tokens          # ← both dropped
    return llm_mod.generate(user, "")
```

The `LLMClient` Protocol contracts `complete(system, user, max_tokens)`. The sync implementation discards the system prompt entirely. Any code using the sync path (e.g., `complete_task` wired through `RAGContext.llm`) gets no system prompt, producing context-free LLM responses.

The async path (`complete_async`) correctly forwards all parameters — so the bug is sync-only.

**Fix:** Wire `complete()` to `llm_mod.generate_async` run inside `asyncio.run()`, or reimplement using `_call_openai_compat` directly, passing `system` and `max_tokens`.

---

### B3 — Canvas nodes/edges are stored but completely ignored by the compiler

**Files:** `src/local_rag/design/schema.py`, `src/local_rag/design/compiler.py`

Every `PlatformDesign` and `LibraryDesign` persists `canvas_nodes: list[CanvasNode]` and `canvas_edges: list[CanvasEdge]`. Neither `compiler.py` nor `validator.py` reads them. The compiler derives everything from the `blocks` dict. The visual drag-and-drop canvas is **purely cosmetic** — wiring connections between blocks has zero runtime effect.

**Impact:** Operators who wire blocks via the canvas expect it to affect the pipeline. It does not. The only thing that matters is the block configuration panel.

**Fix (near-term):** Document this explicitly in `RAG_BUILDER.md` ("canvas layout is cosmetic; block configuration drives compilation"). **Fix (correct):** Define a compiler rule set where edges between blocks enforce ordering or inheritance, and the compiler validates that all required edges exist.

---

### B4 — Four plugin registries have write but no read accessor

**File:** `src/local_rag/plugins/registry.py`

`_rerankers`, `_llm_providers`, `_formatters`, `_enrichers` all accept `register_*` calls, but there are **no corresponding `get_*_registry()` functions** for these four types. Only `get_parser_registry()` and `get_backend_registry()` exist.

`providers/factory.py` hardcodes reranker dispatch via env vars, completely bypassing `_rerankers`. Any `@register_reranker("custom")` decorator silently writes into a dict that is never read.

**Fix:** Add `get_reranker_registry()`, `get_llm_provider_registry()`, `get_formatter_registry()`, `get_enricher_registry()` to `registry.py`. Wire `providers/factory.py:build_reranker()` to check `get_reranker_registry()` before falling back to hardcoded dispatch.

---

### B5 — `export_to_app` does not substitute `__APP_NAME__` in Python files

**Files:** `src/local_rag/project/loader.py` (`export_to_app`), `templates/app/config.py`, `templates/app/mcp_server.py`

`export_to_app()` copies template files to `apps/<name>/` and substitutes `__APP_NAME__` only in `.env.example`. The generated `apps/<name>/config.py` still contains `COLLECTION_NAME = "__APP_NAME___kb"` and the MCP server still says `"__APP_NAME__"`. Any exported app is broken on first run.

**Fix:** In `export_to_app()`, also call `str.replace("__APP_NAME__", app_name)` on the content of `config.py` and `mcp_server.py` before writing.

---

### B6 — `duplicate_project` does not add a workspace node

**File:** `src/local_rag/project/loader.py:duplicate_project()`

`duplicate_project(source_id, new_id)` creates a manifest and directories but never calls `workspace.operations.add_node()`. The cloned project is invisible in the product UI tree and excluded from scoped search until a node is manually added. The API route `POST /api/projects/{id}/duplicate` returns success but the result is orphaned.

**Fix:** After creating the manifest, add a `NODE_COLLECTION` entry to the workspace under the same parent as the source project.

---

### B7 — `validate_generation_config()` is defined but never called

**File:** `src/local_rag/generation/config.py:validate_generation_config()`

This function validates context profile ID, non-empty system prompt, and template variable presence. It is never called in `generation_from_manifest()`, `GenerationPipeline.__init__()`, or the API layer. A library with a blank system prompt or an invalid profile ID silently produces bad generation with no warning.

**Fix:** Call `validate_generation_config(cfg)` at the end of `generation_from_manifest()` and surface issues as warnings via the logger.

---

### B8 — `RAGApp` lifecycle hooks are defined but never fired

**File:** `src/local_rag/core/app.py`

`RAGApp` declares 8 hook slots: `before_startup`, `after_startup`, `before_shutdown`, `after_shutdown`, `before_ingest`, `after_ingest`, `before_search`, `after_search`. Only `after_startup` and `after_shutdown` are fired. The four operational hooks (`before/after_ingest`, `before/after_search`) are never called internally — `ingest_pipeline()` returns a pipeline without triggering them; `engine.search()` never calls them.

**Fix:** In `ingest_pipeline()`, wrap the returned pipeline's `run()` call to fire `before_ingest`/`after_ingest`. In `engine.search()`, fire `before_search(query)` and `after_search(outcome)`.

---

### B9 — `/api/generate/stream` is fake streaming

**File:** `api/routes/generate.py:generate_answer_stream()`

The `/api/generate/stream` endpoint uses SSE format but runs the **full pipeline**, buffers the complete answer, then sends a single `data:` event. There is no incremental token delivery. UI developers who implement a streaming consumer will see no benefit over the regular `/api/generate` endpoint.

**Fix:** Implement real streaming in `llm.py` using `httpx` streaming mode (`iter_text`) for OpenAI-compat providers. Pass a `StreamingResponse` callback through `GenerationPipeline`. See section 5 for the full streaming addition.

---

### B10 — `plugins/discovery.py` silently drops LLM provider entry points

**File:** `src/local_rag/plugins/discovery.py:30-42`

`_ENTRY_GROUPS` includes `"local_rag.llm_providers"`, but the dispatch loop only handles `local_rag.parsers`, `local_rag.backends`, and `local_rag.rerankers`. The `llm_providers` group is iterated but falls through with no `register_llm_class()` call. Third-party LLM provider packages installed via entry points silently fail to register.

**Fix:** Add `elif group == "local_rag.llm_providers": register_llm_class(ep.name, ep.load())` to the dispatch loop.

---

### B11 — API authentication middleware is not wired

**File:** `api/main.py`

`api/middleware/api_key.py` exists but is never imported in `api/main.py`. The entire API surface — `/api/search`, `/api/ingest`, `/api/generate`, `/api/config`, `/api/builder/*` — is unauthenticated. Any network-reachable deployment is fully open.

**Fix:** Import `ApiKeyMiddleware` in `api/main.py` and add it to the FastAPI app (or wire it inside `create_bench_app()`). Guard with `API_KEY_ENABLED` flag so local dev mode can bypass it.

---

### B12 — `INGEST_CORPUS_TAGS` is in config but never written to `IngestConfig`

**Files:** `src/local_rag/runtime_config/resolver.py`, `src/local_rag/core/rag_config.py`, `src/local_rag/core/config_builder.py`

`INGEST_CORPUS_TAGS` is in `RUNTIME_CONFIG_KEYS`, `ALLOWED_CONFIG_KEYS`, `BUILTIN_DEFAULTS`, and `_EXTRA_RUNTIME_KEYS`. But `IngestConfig` has no `corpus_tags` field, and `config_builder.from_values()` never reads this key into the config object. The env var is parsed but silently dropped. Corpus tags set via the API or `.env` have no effect on the ingest pipeline.

`corpus_tags.py` reads directly from the env var at call time (`os.environ`) — bypassing the config system entirely. This is a different (working) path, but the config system's awareness of the key is dead.

**Fix:** Either add `corpus_tags: dict` to `IngestConfig` and read it in `config_builder.from_values()`, or remove `INGEST_CORPUS_TAGS` from `RUNTIME_CONFIG_KEYS` to stop pretending the config system manages it.

---

### B13 — `build_chroma_where` imported but unused in `GenerationPipeline`

**File:** `src/local_rag/generation/pipeline.py`

`from local_rag.index.chroma_filters import build_chroma_where` is imported but never called. The `where` dict is passed through from the caller as-is. If a caller passes `None`, no filter is applied — which is correct, but the import is dead code causing confusion.

**Fix:** Remove the unused import, or document that `where` must be built by callers using `build_chroma_where()`.

---

### B14 — `RERANKER_MICRO_BATCH_SIZE` configured but reranker predicts on full list

**Files:** `src/local_rag/reranker.py`, `src/local_rag/settings_schema.py`, `src/local_rag/core/rag_config.py`

`RERANKER_MICRO_BATCH_SIZE` appears in config and schema, implying batched CrossEncoder inference. The actual `_cross_encoder_local_rerank()` calls `_ce_model.predict(pairs)` on all pairs at once — no batching. For large candidate pools (e.g., pool multiplier=5, max_results=20 → 100 pairs), this loads all pairs into a single GPU/CPU batch, risking OOM on low-RAM systems.

**Fix:** Implement micro-batching in `_cross_encoder_local_rerank()` using `RERANKER_MICRO_BATCH_SIZE`.

---

### B15 — `lru_cache` on `load_catalog()` is never invalidated after model download

**Files:** `src/local_rag/compatibility/catalog.py:15`, `src/local_rag/compatibility/stacks.py:16`

Both `load_catalog()` and `load_search_stacks()` use `@lru_cache(maxsize=1)`. After `POST /api/models/download` installs a new model, neither cache is cleared. The new model is on disk but invisible to compatibility checks and the builder model picker until process restart.

**Fix:** Call `load_catalog.cache_clear()` and `load_search_stacks.cache_clear()` at the end of the `POST /api/models/download` route handler.

---

### B16 — `vectorstore.db` deprecated proxy still called internally

**File:** `src/local_rag/vectorstore.py` (`sync_vectorstore_if_kb_rebuilt_externally`)

`_DeprecatedDbProxy` is used internally in `sync_vectorstore_if_kb_rebuilt_externally()` via `db.load()`. This emits `DeprecationWarning` on every KB sync tick — which is logged noise in production.

**Fix:** Replace `db.load()` with `get_db().load()` in `sync_vectorstore_if_kb_rebuilt_externally()`.

---

### B17 — BM25 JSON corpus writes plaintext tokens even when encryption is enabled

**File:** `src/local_rag/index/bm25_store.py:rebuild_bm25_from_collection()`

`rebuild_bm25_from_collection()` writes `tokenized` (built from plaintext) to the JSON sidecar regardless of `is_db_encryption_enabled()`. Documents are encrypted in Chroma, but the BM25 JSON file leaks the full tokenized vocabulary in plaintext. An attacker with filesystem access can reconstruct a significant portion of document content from the token lists.

**Fix:** When encryption is enabled, either skip writing the JSON sidecar (pickle-only path) or encrypt the JSON file with the same key.

---

### B18 — Inconsistent confidence thresholds between `/api/search` and `/api/rfp/fill`

**Files:** `api/routes/rfp.py:18`, `src/local_rag/config.py` (`RETRIEVAL_CONFIDENCE_THRESHOLD`)

`rfp.py` hard-codes `CONFIDENCE_THRESHOLD = 0.5`. The global config default is `0.45`. The RFP fill route uses a higher threshold than all other retrieval paths, producing different results for the same query depending on which endpoint is called. No documentation explains the discrepancy.

**Fix:** Remove the hardcoded `0.5` in `rfp.py` and use `config.RETRIEVAL_CONFIDENCE_THRESHOLD`.

---

## 3. Incomplete Implementations — Partially Built

These features exist in code but are missing critical pieces to be fully functional.

---

### I1 — Providers layer: missing `providers/vector_store/`, `providers/sparse_index/`, `providers/parsers/`, `providers/llm/anthropic.py`

**Files:** `src/local_rag/providers/factory.py`, `src/local_rag/adapters/`, `docs/FRAMEWORK_PRODUCT_ANALYSIS.md` (Gap 7)

The target `RAGContext` architecture splits index operations into three separate providers: `VectorStore`, `SparseIndex`, `EmbeddingProvider`. Currently `RAGContext.index_backend` holds a monolithic `ChromaBm25Backend` that combines all three. This is documented as a known MVP tradeoff.

What's missing:
- `providers/vector_store/chroma.py` — `VectorStore` protocol implementation
- `providers/sparse_index/bm25.py` — `SparseIndex` protocol implementation
- `providers/parsers/` directory — built-in `DocumentParser` implementations for PDF, DOCX, etc.
- `providers/llm/anthropic.py` — `LLMClient` protocol implementation for Anthropic native API

Without these, the `contracts/` protocols are declarations with no first-party implementations wired through the plugin system. Third-party plugins have nothing to model against.

---

### I2 — `RAGContext` missing component slots: `query_expander`, `formatter`, `parsers`, `enrichers`

**File:** `src/local_rag/core/context.py`

Current `RAGContext` fields: `config`, `index_backend`, `reranker`, `llm`, `manifest`.

Per the roadmap target architecture:

```python
@dataclass
class RAGContext:
    config: RAGConfig
    index_backend: IndexBackend        # MVP monolith (keep for now)
    reranker: Reranker
    llm: LLMClient
    manifest: dict | None
    # MISSING:
    query_expander: QueryExpander      # currently hardcoded in vectorstore.py
    formatter: ContextFormatter        # currently hardcoded in generation/pipeline.py
    parsers: dict[str, DocumentParser] # currently hardcoded in parse_files.py
    enrichers: list[ChunkEnricher]     # currently hardcoded in doc_enricher.py
```

Without these slots, query expansion, context formatting, parsing, and enrichment cannot be injected or mocked in tests — they always use the hardcoded module-level paths.

---

### I3 — Cloud reranker backends exist but are not wired into retrieval dispatch

**Files:** `src/local_rag/cloud/rerankers/` (Gemini, Jina, TIR), `src/local_rag/reranker.py`

`providers/factory.py:build_reranker()` does dispatch on `RERANK_PROVIDER` env var to Gemini/Jina/TIR cloud backends. But `reranker.py` (the module-level API used by `retrieval.py`) only calls the local CrossEncoder path — it never checks `RERANK_PROVIDER`. The UI exposes a reranker provider dropdown. The backend dispatch chain is:

```
retrieval.py → reranker.rerank() → _effective_local_rerank() → CrossEncoder only
```

The cloud reranker classes exist and compile, but the reranker module function never calls them.

**Fix:** `reranker.py` should check `config.RERANK_PROVIDER` and dispatch to the appropriate backend (via `build_reranker()` factory) when cloud provider is configured.

---

### I4 — `IngestResult` lacks `quarantined` and `skipped` counters

**File:** `src/local_rag/ingest/types.py`

`IngestResult(added, deleted, unchanged, errors, elapsed_ms)` — chunks dropped by `content_safety.py` (injection detected) are silently omitted. The caller sees `added=0, errors=0` with no indication that a chunk was quarantined. Security-sensitive ingest flows have no audit trail for what was dropped and why.

**Fix:** Add `quarantined: int = 0` to `IngestResult`. Increment it in `build_db.py` when `ContentSafetyReport.is_suspicious` is True and the chunk is dropped.

---

### I5 — `GenerationPipeline.retrieve_and_generate()` is not thread-safe

**File:** `src/local_rag/generation/runtime.py`

`generation_llm_env(cfg)` is a context manager that mutates `os.environ` to set `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_BASE_URL` for the duration of the generation call. In a multi-threaded FastAPI server, concurrent requests with different `GenerationConfig` objects will overwrite each other's env vars, producing unpredictable LLM routing.

**Fix:** Replace `os.environ` mutation with a thread-local or contextvar-scoped config override that `llm.py` reads at call time. `LLMClient` already has an injection slot in `RAGContext.llm` — the correct fix is for `GenerationPipeline` to construct an `LLMClient` with the right credentials and pass it to `llm.generate_async()` directly rather than mutating globals.

---

### I6 — `_manager_cache` in `vectorstore.py` grows without bound

**File:** `src/local_rag/vectorstore.py`

`_manager_cache: dict[str, VectorStoreManager]` accumulates one entry per unique `(VECTOR_DB_PATH, COLLECTION_NAME, EMBEDDING_MODEL)` triplet. In a long-running multi-project server where operators switch between collections, this holds multiple fully-loaded `SentenceTransformer` models simultaneously — each consuming 300–1000 MB RAM.

**Fix:** Apply an LRU eviction policy (e.g., `functools.lru_cache` or a manual `OrderedDict` with max size = 2–3). On eviction, call `manager.reset_binding()` to release Chroma client handles.

---

### I7 — Credential store has no delete operation

**Files:** `src/local_rag/design/credentials.py`, `api/routes/builder.py`

`upsert_credential()` and `list_credentials()` exist. There is no `delete_credential()` function and no `DELETE /api/builder/credentials/{id}` route. Stale API keys accumulate in `credentials.json` indefinitely. The builder UI shows a "Test" action per credential but no "Delete".

**Fix:** Add `delete_credential(credential_id, *, scope)` to `credentials.py` and a `DELETE /api/builder/credentials/{credential_id}` route.

---

### I8 — Soft-delete creates `.archived` dirs with no restore path

**File:** `src/local_rag/workspace/project_factory.py:delete_collection_project(hard=False)`

Soft-delete renames `<project_id>/` to `<project_id>.archived/`. There is no `restore_collection_project()` function and no API or UI endpoint to list or restore archived collections. Data is preserved but permanently inaccessible through the product.

**Fix:** Add `restore_collection_project(project_id)` and `list_archived_projects()` to `project_factory.py`. Expose `GET /api/projects/archived` and `POST /api/projects/{id}/restore` routes.

---

### I9 — `workspace.yaml` read from disk on every mutation (O(n) disk I/O per op)

**File:** `src/local_rag/workspace/operations.py`

Every `add_node()`, `update_node()`, `move_node()`, `delete_node()` calls `load_workspace()` which always reads from disk. Additionally, `build_structure_response()` calls `load_manifest()` for every library node on every structure tree fetch. A workspace with 20 collections does 20 disk reads on every navigation in the product UI.

**Fix:** Add a process-level workspace cache (a `threading.Lock`-protected module global, or use the existing `_manifest_cache` pattern from `project/loader.py`) with invalidation on `save_workspace()`.

---

### I10 — `mcp_snippet.py` uses bare `python` as command

**File:** `src/local_rag/project/mcp_snippet.py`

The generated Claude Desktop config snippet uses `"python"` as the command. This will use the system Python, not the project's `.venv`. On most developer machines, the system Python doesn't have `local_rag` installed.

**Fix:** Resolve the venv Python path at snippet generation time: look for `.venv/Scripts/python.exe` (Windows) or `.venv/bin/python` (Unix) under `config.PROJECT_ROOT`. Fall back to `sys.executable`.

---

### I11 — `probe_model()` returns `dimensions=None` for unknown models, silently bypassing mismatch detection

**File:** `src/local_rag/compatibility/probe.py`, `src/local_rag/compatibility/fingerprint.py`

For an unknown model with `load_weights=False`, `probe_model()` returns `dimensions=None`. `build_fingerprint_from_manifest()` uses `int(fp.get("dimensions", 0))` — which is `0`. `compare_fingerprints()` short-circuits with `if stored.dimensions and current.dimensions` — so both sides being `0` passes silently.

A user who brings their own HuggingFace model (not in the catalog, not matching the heuristic patterns) will never get a `DIMENSION_MISMATCH` warning even if they switch between incompatible models.

**Fix:** Add the unknown model's name to `_KNOWN_DIMS` heuristics, or — on fingerprint build — when dimensions is `None`, explicitly store a sentinel (`-1`) and raise `REINGEST_REQUIRED` with an "unknown model, re-ingest required" message.

---

### I12 — `execute_scoped_search()` fan-out races on module-level vectorstore state

**File:** `src/local_rag/workspace/scoped_search.py`

`_search_one_project()` runs inside `ThreadPoolExecutor` workers. Each worker calls `vectorstore.load()` which reads and writes `_manager_cache` — a module-level dict with no lock. Concurrent loads across projects can race on cache key writes.

**Fix:** Add a `threading.Lock` around `_manager_cache` access in `vectorstore.py`, or use `threading.local()` per worker thread.

---

## 4. Framework Kernel Gaps — Vision vs Reality

`docs/PRODUCT_VISION.md §14` explicitly lists 8 things that should be in the kernel. Here is the true state of each:

---

### K1 — Prompt Template Registry

**Vision:** `load_template(id)` callable from product UI and API; versioned; validated.

**Reality:** `generation/template_registry.py` exists with `TemplateRegistry` class. Built-in templates (`general-qa`, `rfp-response`) in YAML. User templates in `projects/_workspace/templates/`.

**What's missing:**
- Per-project template directories (all user templates share `_workspace`)
- Template validation (no check that `{{question}}` exists in `user_template`)
- The singleton `_default_registry` is stateless — re-scans filesystem on every `list()` call; no benefit to the singleton
- No `update_template()` path that edits in-place and saves
- `register_formatter` not exported from top-level `local_rag.__init__`

**What to add:** Template validation in `TemplateRegistry.save()`. Per-project template subdirectory support. Cache with invalidation on `save()`/`delete()`.

---

### K2 — Free-Tree Workspace Validator

**Vision:** Single `validate_workspace_tree(nodes)` callable, no duplication.

**Reality:** `workspace/validator.py` exists with `validate_workspace()`, flexible+fixed modes, cycle detection. Used correctly by `workspace/loader.py`.

**What's missing:**
- Cycle detection in `_validate_workspace_flexible` path (only in `validate_move`)
- Tags not propagated recursively on `move_node` to descendant libraries
- No maximum nesting depth enforcement
- O(n) disk reads per mutation (see I9)

**What to add:** Call `_has_cycle()` inside `_validate_workspace_flexible`. Add `_propagate_tags_to_descendants()` call in `move_node()`. Add `MAX_TREE_DEPTH` validation.

---

### K3 — Model Downloader / Local Folder Manager

**Vision:** Download HF models to `models/local/`, verify checksums, register in catalog.

**Reality:** `models/downloader.py`, `models/local_registry.py`, `models/paths.py`, `models/startup.py` all exist and work.

**What's missing:**
- After download, `load_catalog.cache_clear()` is not called — new model invisible to compatibility engine until restart (B15)
- No integrity re-verification on subsequent use (hash computed once at download)
- `registry.json` writes are not atomic — concurrent registrations can corrupt the file
- No `uninstall_model()` function or `DELETE /api/models/local/{model_id}` route

**What to add:** Cache clear after download. Atomic registry write (write-then-rename). `uninstall_model()`.

---

### K4 — Generation Pipeline (retrieve → format → generate → cited answer)

**Vision:** Single callable from product routes; no manual pipeline assembly.

**Reality:** `generation/pipeline.py` has `GenerationPipeline` class with `retrieve_and_generate(question)`. Module-level `retrieve_and_generate()` convenience function exists. The API route uses `GenerationPipeline` directly.

**What's missing:**
- Thread-safety (env var mutation — see I5 / B9)
- Streaming token delivery (B9)
- `validate_generation_config()` not called at construction (B7)
- New `GenerationPipeline` created per API call (no caching; re-reads prompt files)
- No citation extraction in result — `GenerateResult` has no `citations` field
- `build_chroma_where` imported but unused (B13)

**What to add:** Thread-safe LLM credential injection. Streaming via `AsyncGenerator`. `citations: list[str]` on `GenerateResult`. Cached `GenerationPipeline` per project.

---

### K5 — Scoped Search Fan-Out

**Vision:** `execute_scoped_search(project_ids, query)` in `local_rag/workspace/` or `local_rag/retrieval/`.

**Reality:** `workspace/scoped_search.py` exists with `execute_scoped_search()` using `ThreadPoolExecutor`. Called by `api/routes/workspace.py`.

**What's missing:**
- Thread-safety on `_manager_cache` (I12)
- Status aggregation is lossy (only last project's status kept)
- `max_results` is per-project, not global cap
- `ScopedSearchOutcome` not exported from `local_rag.__init__`

**What to add:** Lock on `_manager_cache`. Aggregate status (count OK vs failed projects). Global result cap parameter.

---

### K6 — Incremental Ingest Tracker

**Vision:** Single source of truth for which files/chunks are new vs unchanged vs deleted.

**Reality:** `ingest/incremental.py` exists with `apply_incremental_ingest()`, content-hash diffing against Chroma.

**What's missing:**
- `ingest_one_file.py` bypasses the incremental tracker's batch_size (hardcodes 10 instead of `config.INGEST_BATCH_SIZE`)
- `unchanged` count calculation is off-by-one (subtracts `to_add` from old-set size, but `to_add` items were never in old set)
- No transaction/rollback: if add step fails after deletions, chunks are lost
- `IngestResult` has no `quarantined` counter (I4)

**What to add:** Fix unchanged-count math. Add rollback on partial failure. Fix `ingest_one_file.py` to use `config.INGEST_BATCH_SIZE`.

---

### K7 — Credential Store Abstraction

**Vision:** Proper encrypted-at-rest store with clean API; not tied to the design module.

**Reality:** `design/credentials.py` — stores in `projects/_workspace/credentials.json`, AES-256-GCM via `db_crypto`.

**What's missing:**
- No `delete_credential()` (I7 / B7 area)
- Multi-scope support exists in file format but all API calls hardcode `scope="default"`
- No TTL/expiry on credentials
- Still tied to `design/` — should be `src/local_rag/credentials/` or `src/local_rag/security/`
- No key rotation path

**What to add:** `delete_credential()`. Expose scope parameter in API. Move to `src/local_rag/security/credentials.py`.

---

### K8 — SystemHealth Probe

**Vision:** Single `SystemHealth` object reporting vectorstore, models, and index readiness; used by all three surfaces (product UI, bench, MCP).

**Reality:** Three independent health implementations:
- `RAGApp.health()` — returns `{started, vector_store, reranker, llm, models}`
- `api/routes/health.py` — `GET /api/health` with `HealthResponse`
- `apps/rfp/mcp_server.py` — `get_knowledge_base_status()` tool

All three return different shapes and check different things.

**What to add:** `src/local_rag/health.py` with a `SystemHealth` dataclass and `probe_health(ctx: RAGContext) -> SystemHealth` function. All three surfaces call this one function and format the result for their own presentation.

---

## 5. What to Add Next — Prioritized Backlog

Ordered by impact against the MVP vision. Items marked **[KERNEL]** should live in `src/local_rag/`; items marked **[API]** in `api/routes/`; items marked **[UI]** in `ui/src/`.

---

### Priority 1 — Fix the Broken Things (Sections 2 + 3)

All 18 items in Section 2 and the 12 items in Section 3 should be addressed before shipping any new features. They represent broken contracts, security holes, and misleading behavior.

---

### Priority 2 — Missing Framework Contracts Wired to Real Implementations

**N1 — `AnthropicLLM` class** [KERNEL]  
`src/local_rag/providers/llm/anthropic.py` — implement `LLMClient` protocol using the `anthropic` SDK (not raw `httpx`). Benefits: prompt caching, streaming, vision, extended thinking. Wire `RAGContextBuilder.from_config()` to use `AnthropicLLM` when `LLM_PROVIDER=anthropic`.

**N2 — `get_reranker_registry()`, `get_llm_provider_registry()`, `get_formatter_registry()`, `get_enricher_registry()`** [KERNEL]  
`src/local_rag/plugins/registry.py` — expose read accessors for the four dead registries. Wire `providers/factory.py:build_reranker()` to check `get_reranker_registry()` first.

**N3 — `SystemHealth` probe** [KERNEL]  
`src/local_rag/health.py` — single `probe_health(ctx) -> SystemHealth` function. Consolidates `RAGApp.health()`, the route handler, and MCP status tool.

**N4 — Real LLM streaming** [KERNEL + API + UI]  
`src/local_rag/llm.py` — add `generate_stream_async(question, context, *, system, ...) -> AsyncGenerator[str, None]` using `httpx` streaming mode. Propagate through `GenerationPipeline`. Wire `api/routes/generate.py` SSE endpoint to use it. Update `ui/src/pages/Search.jsx` to consume streamed tokens.

**N5 — `copy_with()` on `RAGContext`** [KERNEL]  
`src/local_rag/core/context.py` — add `copy_with(**overrides) -> RAGContext` for producing per-request config variants without global mutation. Required for thread-safe generation (fixes I5).

---

### Priority 3 — Generation Pipeline Hardening [KERNEL]

**N6 — Thread-safe LLM credential injection**  
Replace `generation/runtime.py`'s `os.environ` mutation with a `RAGContext.llm` instance constructed with the right credentials. Use `RAGContext.copy_with(llm=llm_instance)` per generation request.

**N7 — Citation extraction in `GenerateResult`**  
`GenerateResult` should carry `citations: list[str]` — source file paths extracted from the XML context that was actually used to produce the answer. `GenerationPipeline.retrieve_and_generate()` should populate this from the `sources` field of ranked results.

**N8 — Cached `GenerationPipeline` per project**  
`GenerationPipeline.__init__` re-reads prompt files from disk on every construction. Cache instances keyed by `(project_id, template_id)` with invalidation when `save_prompt_file()` is called.

**N9 — `validate_generation_config()` called at construction**  
Call it inside `generation_from_manifest()` and emit warnings for any issues found.

---

### Priority 4 — Ingest Pipeline Hardening [KERNEL]

**N10 — Real-time ingest progress callbacks**  
`IngestPipeline.run()` is synchronous with no progress reporting. Add an optional `on_progress: Callable[[str, int, int], None]` callback (phase, completed, total) that the API job tracker can use to update `_job["logs"]` in real time.

**N11 — Async-safe ingest from API route**  
`IngestPipeline.run()` is synchronous and blocks the FastAPI event loop when called directly (the subprocess workaround exists but bypasses the Python API). Add an `async def run_async()` that uses `asyncio.get_event_loop().run_in_executor()` to run the sync pipeline without blocking.

**N12 — Fix incremental unchanged-count math**  
`incremental.py:apply_incremental_ingest()` — the `unchanged` calculation subtracts `to_add` from `old_size - ids_to_delete`, but `to_add` items were never in the old set. Fix: `unchanged = len(old_hash_to_id) - len(ids_to_delete)`.

**N13 — Add `quarantined` counter to `IngestResult`**  
Track chunks dropped by `content_safety.py` in a `quarantined: int = 0` field.

**N14 — Per-page splitting for prose PDFs**  
When pdfplumber is absent or `INGEST_PDF_TABLE_MODE=markitdown_only`, the entire MarkItDown output splits on `\n---\n` only. For long PDFs without horizontal rules, this produces one giant section. Add a page-boundary split pass after MarkItDown conversion.

---

### Priority 5 — Plugin System Completion [KERNEL]

**N15 — Built-in parsers as registered plugins**  
Split `ingest/parse_files.py` into per-format parser classes (`PdfParser`, `DocxParser`, `ExcelParser`, etc.) each decorated with `@register_parser(".pdf")` etc. Add `[project.entry-points."local_rag.parsers"]` to `pyproject.toml`. This makes built-in parsers overridable by third-party packages.

**N16 — `local_rag.parsers` entry points in `pyproject.toml`**  
Currently only `local_rag.backends` is declared. Add entry-point groups for `local_rag.parsers`, `local_rag.rerankers`, `local_rag.llm_providers`.

**N17 — Corpus tag keys extensible from manifest**  
`corpus_tags.py:ALLOWED_CORPUS_TAG_KEYS` is a hardcoded `frozenset`. Add a `corpus.allowed_tags` field to `ProjectManifest` that extends the default set. At ingest time, use `manifest.corpus.allowed_tags + ALLOWED_CORPUS_TAG_KEYS`.

---

### Priority 6 — Context Formatting Extensibility [KERNEL]

**N18 — Formatting profiles from manifest**  
`formatting/profiles.py` has exactly two hardcoded profiles (`"default"`, `"rfp"`). New profiles require code changes. Add a manifest-level `generation.context_profile` that can reference:
- a built-in profile ID, or  
- an inline definition `{root_tag, preamble}`

**N19 — `register_formatter` exported from `local_rag.__init__`**  
Currently accessible only via `local_rag.plugins.decorators` — add to `__all__` in `__init__.py`.

---

### Priority 7 — Security Hardening [KERNEL + API]

**N20 — `sanitize_tool_output` as middleware layer**  
Currently `tool_output_sanitize.py` is only called in the MCP path. Prompt-injection content that passes ingest-time safety (sanitize-but-keep mode) reaches REST API callers unfiltered. Add `sanitize_tool_output()` call in `api/routes/search.py` and `api/routes/generate.py` response assembly.

**N21 — `security.db_encryption` flag enforced at collection creation**  
`ProjectManifest.security.db_encryption` is stored but never read. When this flag is `True`, the Chroma collection should be opened with `db_crypto` encryption wrappers active for that project.

**N22 — Content safety audit log**  
`sanitize_chunk_text()` logs warnings but has no persistent record. Add structured JSONL audit entries (file, chunk_index, patterns_matched, was_quarantined) under `logs/content_safety.jsonl` when `RETRIEVAL_AUDIT_ENABLED=true`.

**N23 — API key middleware wired**  
`api/middleware/api_key.py` exists but is not wired in `api/main.py`. Wire it with a `RFP_API_KEY` env var check; when unset in dev mode, allow all traffic (with a startup warning).

---

### Priority 8 — Observable Framework State [KERNEL]

**N24 — `TraceSpan` primitive**  
For Phase 3 (Observability) to work, trace collection infrastructure must be in the kernel from day one, even if disabled by default. Add:

```python
@dataclass
class TraceSpan:
    name: str
    start_ms: float
    end_ms: float
    metadata: dict[str, Any]
```

Collect spans in `RetrievalEngine.search()` (retrieval_ms, rerank_ms, expansion_ms) and `GenerationPipeline.retrieve_and_generate()` (generation_ms). Store as `RetrievalOutcome.spans` and `GenerateResult.spans`. Write to `projects/{id}/traces/` when `TRACES_ENABLED=true`.

**N25 — Retrieval audit log improvements**  
`retrieval_audit.py` appends to a single unbounded file. Add log rotation (max 10 MB, 3 backups) and a `GET /api/logs/audit` endpoint that reads the last N entries.

---

## 6. UI Gaps — Product Surface

These are product UI features missing from `ui/src/`.

---

### U1 — No streaming answer display  
`Search.jsx` waits for the full answer before rendering. Once N4 (streaming LLM) is built in the kernel, update the generate call to consume SSE tokens and append to the answer textarea in real time.

### U2 — No settings or status page in Product UI  
`ProductApp` has zero access to `/api/config`. Operators must switch to the Bench UI (different browser port) to configure LLM providers, embedding models, or retrieval parameters. Add a minimal "Platform Settings" tab to the product UI's `ProductApp`.

### U3 — Metadata filter inputs have no autocomplete  
`Search.jsx` — all 6 filter fields are free-text inputs. Should be dropdowns populated from `GET /api/projects/{id}/metadata-values?field=team` (a new API endpoint that queries unique metadata values from the active Chroma collection).

### U4 — No copy-to-clipboard on generated answers  
`Search.jsx` — add a clipboard copy button on the answer box.

### U5 — No query history  
Neither the bench search playground nor the product Try & Connect panel retains prior queries. Add a session-level query history list (local state, 10 entries) with click-to-reuse.

### U6 — No per-quality scoring in Benchmark  
`Benchmark.jsx` — measures latency only. No ground-truth comparison, LLM-as-judge, or manual pass/fail flagging per row.

### U7 — Benchmark results not persisted  
Rows are held in component state; navigating away destroys them. Add `localStorage` autosave of the last benchmark run (rows + meta + profile).

### U8 — No onboarding wizard  
`copy.js` defines a 6-step wizard (`STEPS`: Name, Structure, Database, Files, Quality, Try & connect) with full copy strings, but no step-wizard UI component exists. The product UI uses flat tabs instead. For first-time operators, a guided flow would significantly reduce time-to-first-query.

### U9 — Canvas node drag placement not persistent  
In `PlatformBuilder.jsx`, node positions are reset from `PLATFORM_BLOCKS` coordinates on every `design`/`selectedBlock` state change, making drag placement non-persistent between interactions.

### U10 — No ingest progress indicator  
`KnowledgeBase.jsx` — the running job shows a raw log stream but no percentage, step progress bar, or "N of M files processed" indicator.

### U11 — Log panel has no text search or download  
`LogPanel.jsx` — with up to 500 entries visible, there is no keyword filter and no way to download the log buffer.

### U12 — Filter metadata values endpoint needed  
New `GET /api/projects/{id}/metadata-values` API endpoint — queries Chroma metadata for unique values per tag key (team, doc_year, corpus_type, business_unit). Powers U3.

---

## 7. Post-MVP Alignment — Phases 3–7

These are explicitly out of scope for MVP but should influence kernel decisions today.

| Phase | Feature | Kernel Decision Needed Now |
|-------|---------|---------------------------|
| **3 — Observability** | Trace spans, trace viewer in product UI | `TraceSpan` primitive in kernel (N24). `GenerateResult.spans` field. Storage under `projects/{id}/traces/`. |
| **4 — Eval / A-B** | Golden query sets, side-by-side pipeline comparison | `EvalSuite` dataclass in kernel. `GET /api/builder/libraries/{id}/eval/run` endpoint placeholder. |
| **5 — Connectors** | S3, Google Drive, Notion, local folder CRON sync | `SourceConnector` protocol in `contracts/`. Register via `@register_connector`. No implementation needed now; protocol definition stabilizes the interface. |
| **6 — Deploy Node** | Per-library REST chat endpoint + embeddable widget | `DeployEndpoint` concept in design schema. `POST /api/projects/{id}/deploy` route stub. |
| **7 — SaaS / Multi-tenancy** | Org-level tenant isolation, RBAC | `set_active_manifest()` must stop writing to a module global (state.py `_active_manifest`) — it must become a contextvar-only path. This is a blocker for SaaS and needs to be addressed before Phase 7 starts. |

---

## 8. Structural / Technical Debt

These are not bugs but architectural decisions that compound over time if not addressed.

---

### D1 — Two parallel config sync paths coexist

`runtime_config/sync.py:sync_config_module()` (old path) and `core/config_builder.py:apply_config_to_module()` (new path) both write to `local_rag.config` module attributes. Both are called on every `reload_runtime_config()`. If their clamping logic ever diverges, the config module and `RAGConfig` will be inconsistent. The old sync path should be removed once `RAGConfig` is the sole authority.

---

### D2 — `_active_manifest` is a module global (SaaS blocker)

`runtime_config/state.py:_active_manifest` is the active project manifest for the process. When two concurrent requests operate on different projects, the last `set_active_manifest()` call wins globally. The contextvar path (`_request_manifest`) exists and is the correct approach. `set_active_manifest()` should emit `DeprecationWarning` now so call sites are identified before SaaS work begins.

---

### D3 — `core/` and `ingestor/` shim directories

Every file in `core/` and `ingestor/` is a 9-line `import * from local_rag.*` wrapper. They exist for backward compatibility. They should be removed in v0.3.0 after verifying no external callers depend on them. The `DeprecationWarning` is already emitted on import — the next step is deletion.

---

### D4 — `ARCHITECTURE.md` tuning preset table does not match code

`ARCHITECTURE.md` shows: Strict = 0.65, Balanced = 0.55, Permissive = 0.45. Code in `inference/presets.py` shows: Balanced = 0.45, Permissive = 0.45 (same threshold, different pool multiplier). The doc is wrong. An operator reading the doc and calibrating their deployment will use the wrong threshold.

**Fix:** Update `ARCHITECTURE.md` tuning table to match the code values. Add a note explaining that Permissive differs by pool multiplier and rescue flag, not threshold.

---

### D5 — Missing documentation files

Two documents are referenced across the codebase but do not exist:
- `docs/ADOPTION.md` — referenced by `docs/FRAMEWORK.md`
- `docs/WORKSPACE_STRUCTURE.md` — referenced by `docs/RAG_STUDIO.md`, `CONFIGURATION.md`, `RAG_BUILDER.md`

---

### D6 — `Settings` pydantic model covers only 17 of 55 runtime config keys

`settings.py:Settings` is documented as the typed settings interface for programmatic use, but it omits LLM config, reranker quantization, most ingest settings, and all logging/security settings. `RAGConfig` (via `get_active_rag_config()`) is the complete view. `Settings` is a historical artifact that should either be expanded or deprecated in favor of `RAGConfig`.

---

### D7 — `permissions` field on `StructureNode` is persisted but never enforced

`workspace/schema.py:StructureNode.permissions` is serialized to `workspace.yaml` but no code path reads or enforces it. It creates a false expectation of access control. Either remove the field or add an enforcement stub that always returns True (with a note: "RBAC post-MVP").

---

### D8 — `QdrantBackend` placeholder in the registry raises `NotImplementedError`

`index/registry.py:QdrantBackend` is registered as `_BACKENDS["qdrant"]`. If a manifest specifies `backend: qdrant`, the registry returns a `QdrantBackend` instance that raises `NotImplementedError` on `load()`. The validator blocks it with `DESIGN_QDRANT_NOT_READY` — but only at design compile time. A hand-edited `kb.project.yaml` with `backend: qdrant` would pass validation and fail at runtime with an unhandled `NotImplementedError`. **Fix:** Either remove `QdrantBackend` from `_BACKENDS` until it's implemented, or make `load()` return `False` with a user-friendly error message instead of raising.

---

## Summary — What to Build, in Order

```
IMMEDIATE (fix broken things):
  B1–B18: pyproject version, OpenAICompatLLM.complete(), canvas being cosmetic,
          dead plugin registries, export_to_app template substitution, duplicate_project
          orphaning, validate_generation_config, unfired hooks, fake streaming,
          INGEST_CORPUS_TAGS dead config, API auth, BM25 encryption leak,
          inconsistent confidence thresholds, cache invalidation, etc.

SHORT-TERM (complete what's partially built):
  I1–I12: providers layer stubs, RAGContext missing slots, cloud reranker wiring,
           IngestResult quarantine counter, thread-safe generation, cache growth,
           no delete_credential, soft-delete restore, workspace cache, mcp_snippet venv,
           fingerprint unknown model handling, scoped search thread safety.

KERNEL ADDITIONS (what vision says belongs here):
  K1–K8: template registry hardening, workspace validator hardening, model downloader
          cache clearing, generation pipeline hardening, scoped search fixes,
          incremental tracker fixes, credential store move, SystemHealth probe.

NEW CAPABILITIES (what's needed for full MVP):
  N1  AnthropicLLM class
  N2  Plugin registry read accessors wired to factories
  N3  SystemHealth probe (single kernel object)
  N4  Real streaming LLM generation
  N5  RAGContext.copy_with()
  N6  Thread-safe LLM credential injection
  N7  Citation extraction in GenerateResult
  N8  Cached GenerationPipeline per project
  N9  validate_generation_config at construction
  N10 Real-time ingest progress callbacks
  N11 Async-safe IngestPipeline.run_async()
  N12 Incremental unchanged-count fix
  N13 IngestResult.quarantined counter
  N14 Per-page prose PDF splitting
  N15 Built-in parsers as registered plugins
  N16 pyproject.toml entry-point groups for parsers/rerankers/llm_providers
  N17 Corpus tag keys extensible from manifest
  N18 Context formatter profiles from manifest
  N19 register_formatter exported from __init__
  N20 sanitize_tool_output as API middleware
  N21 security.db_encryption enforced at collection creation
  N22 Content safety audit log
  N23 API key middleware wired
  N24 TraceSpan primitive (even if disabled by default)
  N25 Retrieval audit log rotation + read endpoint

UI ADDITIONS:
  U1  Streaming answer display
  U2  Settings tab in Product UI
  U3  Metadata filter autocomplete
  U4  Copy-to-clipboard on answers
  U5  Query history
  U6  Answer quality scoring in Benchmark
  U7  Benchmark result persistence
  U8  Onboarding wizard
  U9  Persistent canvas node positions
  U10 Ingest progress indicator
  U11 Log panel text search + download
  U12 Metadata values API endpoint
```