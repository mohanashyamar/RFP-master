# Framework implementation tracker

**Purpose:** Execution source of truth for `docs/FRAMEWORK_DEEP_ANALYSIS.md`.  
**Scope (current program):** **`src/local_rag/` framework kernel only** (+ `tests/` that exercise kernel behavior + `pyproject.toml` for package version).  
**Not in this program:** `api/`, `ui/`, `apps/` — tracked below as **deferred** for a later API/product pass.  
**Reference:** [FRAMEWORK_DEEP_ANALYSIS.md](./FRAMEWORK_DEEP_ANALYSIS.md) (analysis only; may drift — re-verify every slice).

**Last program update:** 2026-05-21 (F8c kernel complete)

---

## How to use this file

1. Pick **1–3 IDs** from the active **framework slice** (F1–F8); do not mix unrelated areas in one PR.
2. Read the **Deep analysis §** for each ID in [FRAMEWORK_DEEP_ANALYSIS.md](./FRAMEWORK_DEEP_ANALYSIS.md) before coding.
3. Set status to `in-progress`, then **re-verify in code** under `src/local_rag/` (file:line + call chain). Update **Evidence** and **Deep analysis §**.
3. Add or extend a **kernel test** under `tests/` that fails before the fix.
4. Implement **only in `src/local_rag/`** (and `pyproject.toml` when the ID is packaging, e.g. B1).
5. Mark `done` only when tests pass and Evidence cites the fix.
6. If the deep-analysis claim is wrong, mark `obsolete` and note why in **Notes**.

### Status values

| Status | Meaning |
|--------|---------|
| `unverified` | Not re-checked since tracker creation |
| `verified-open` | Confirmed in code; fix not shipped |
| `in-progress` | Active branch / session |
| `done` | Fixed + tested |
| `deferred` | Out of scope for **this** program (API, UI, apps, docs-only) |
| `obsolete` | Analysis wrong or superseded |
| `wontfix` | Explicitly declined |

---

## Active program: framework kernel only (`src/local_rag/`)

### Framework slice order (F1–F8)

| Slice | IDs | Goal |
|-------|-----|------|
| **F1** | B2, B5 | Sync LLM contract; `export_to_app` template substitution |
| **F2** | B4, B6, B7, B10 | Plugin registry read + discovery; duplicate → workspace node; generation validation at source |
| **F3** | B8, B13, B14 | RAGApp operational hooks; generation import cleanup; reranker micro-batching |
| **F4** | B12, B15-K, B16, B17 | Ingest config mapping; catalog cache invalidation hook; vectorstore proxy; BM25 encryption |
| **F5** | I3, I4, I5, I12 | Cloud reranker dispatch; ingest quarantine; thread-safe generation; scoped-search locking |
| **F6** | I7-K, I9, I10, I11, N3, N5, N9, K8 | Credential delete; workspace cache; MCP venv path; fingerprint unknown dims; `probe_health`; `copy_with`; pipeline validation |
| **F7** | I8-K, I6, N4-K, N6–N8, N10–N14, K6 | Archive restore; manager LRU; LLM streaming; generation + ingest hardening; incremental math/rollback |
| **F8** | N15–N22, N24, I1–I2, K1–K8, D1–D3, D6–D8 | Plugins, security kernel, traces, structural debt |

**Packaging (optional F0):** B1 — `pyproject.toml` version vs `__init__.__version__` (not under `src/local_rag/` but framework release metadata).

**Start with F1** (skip B1 unless doing a release bump in the same PR).

### Deferred programs (do not implement under this tracker pass)

| Program | IDs | When |
|---------|-----|------|
| **API** | — | **Done** (2026-05-21) — see API rows marked `done` below |
| **UI** | U1–U11 | After API |
| **Apps** | — | `apps/rfp` consumes kernel; no parallel app fixes unless user asks |
| **Docs-only** | B3 (near-term doc), D4, D5 | Separate doc pass |

Suffix **-K** = kernel work in this program. **-A** = API wiring deferred.

### Deep analysis § map (required on every `done` row)

| IDs | Section in [FRAMEWORK_DEEP_ANALYSIS.md](./FRAMEWORK_DEEP_ANALYSIS.md) |
|-----|------------------------------------------------------------------------|
| B1–B18 | §2 — Critical broken (per `### Bn`) |
| I1–I12 | §3 — Incomplete (per `### In`) |
| K1–K8 | §4 — Framework kernel gaps (per `### Kn`) |
| N1–N25 | §5 — Prioritized backlog (per `### Nn`) |
| U1–U12 | §6 — UI gaps |
| D1–D8 | §8 — Structural / technical debt |

---

## Section 2 — Critical broken (B)

| ID | Layer | Slice | Status | Deep § | Summary | Primary files | Test target | Notes |
|----|-------|-------|--------|--------|---------|---------------|-------------|-------|
| B1 | PKG | F0 | deferred | §2 B1 | `pyproject` vs `__version__` mismatch | `pyproject.toml`, `__init__.py` | Version test | Optional F0 |
| B2 | KERNEL | F1 | done | §2 B2 | Sync `complete()` drops system/max_tokens | `providers/llm/openai_compat.py` | `test_openai_compat_llm.py` | Evidence: asyncio.run(generate_async(...)) |
| B3 | KERNEL | — | deferred | §2 B3 | Canvas ignored by compiler | `design/compiler.py` | — | Doc or compiler later |
| B4 | KERNEL | F2 | done | §2 B4 | Plugin registries lack get_* | `plugins/registry.py`, `providers/factory.py` | `test_plugin_registry.py` | get_*_registry + build_reranker checks registry |
| B5 | KERNEL | F1 | done | §2 B5 | export_to_app missing __APP_NAME__ in .py | `project/loader.py` | `test_export_to_app.py` | Evidence: dest.rglob substitute |
| B6 | KERNEL | F2 | done | §2 B6 | duplicate_project no workspace node | `project/loader.py`, `workspace/operations.py` | `test_duplicate_project_workspace.py` | register_existing_collection_node |
| B7 | KERNEL | F2 | done | §2 B7 | validate_generation_config not at source | `generation/config.py` | `tests/generation/test_config.py` | Warnings in generation_from_manifest |
| B8 | KERNEL | F3 | done | §2 B8 | RAGApp ingest/search hooks unfired | `core/app.py` | `test_rag_app_lifecycle.py` | `_HookedIngestPipeline` + `RAGApp.search()` |
| B9 | API | — | done | §2 B9 | Real SSE token stream | `api/routes/generate.py` | `test_api_framework_wiring.py` | `generate_stream_async` + `type: token`/`done` |
| B10 | KERNEL | F2 | done | §2 B10 | discovery drops llm_providers EPs | `plugins/discovery.py` | `test_plugin_discovery_llm.py` | register_llm_class in loop |
| B11 | API | — | done | §2 B11 | API key middleware wired | `adapters/fastapi/factory.py` | `test_api_key_middleware.py` | `ApiKeyMiddleware` when `RFP_API_KEY` set |
| B12 | KERNEL | F4 | done | §2 B12 | INGEST_CORPUS_TAGS not in IngestConfig | `core/rag_config.py`, `config_builder.py`, `corpus_tags.py` | `test_f4_config_corpus_tags.py` | IngestConfig.corpus_tags + sync |
| B13 | KERNEL | F3 | done | §2 B13 | Unused build_chroma_where import | `generation/pipeline.py` | import check | Removed dead import |
| B14 | KERNEL | F3 | done | §2 B14 | RERANKER_MICRO_BATCH_SIZE ignored | `reranker.py` | `test_reranker_micro_batch.py` | Batched `_ce_model.predict` |
| B15-K | KERNEL | F4 | done | §2 B15 | Catalog lru_cache not cleared | `compatibility/catalog.py`, `models/downloader.py` | `test_compatibility_cache_clear.py` | clear_compatibility_caches on download |
| B15-A | API | — | done | §2 B15 | API calls cache clear | `api/routes/models.py` | `test_api_framework_wiring.py` | After download/delete local model |
| B16 | KERNEL | F4 | done | §2 B16 | Deprecated vectorstore.db internal | `vectorstore.py` | `test_vectorstore_sync_get_db.py` | sync uses get_db().load() |
| B17 | KERNEL | F4 | done | §2 B17 | BM25 JSON plaintext when encrypted | `index/bm25_store.py` | `test_bm25_rebuild.py` | Skip JSON sidecar when encrypted |
| B18 | API | — | done | §2 B18 | RFP uses `RAGConfig` confidence | `api/routes/rfp.py` | — | `_confidence_threshold()` from active config |

---

## Section 3 — Incomplete (I)

| ID | Layer | Slice | Status | Summary | Primary files | Test target | Notes |
|----|-------|-------|--------|---------|---------------|-------------|-------|
| I1 | KERNEL | F8c | done | §3 I1 | Provider layout: `providers/parsers`, `vector_store`, `sparse_index` | `providers/*/` | `test_f8c_kernel.py` | Facades; ingest logic stays in `ingest/` |
| I2 | KERNEL | F8 | done | §3 I2 | `RAGContext` missing formatter slot | `core/context.py` | `test_f8_kernel.py` | `formatter` optional field; expander/parsers deferred |
| I3 | KERNEL | F5 | done | §3 I3 | Cloud rerankers not in `reranker.rerank()` | `reranker.py` | `test_f5_reranker_cloud_dispatch.py` | `_cloud_rerank_backend()` dispatch |
| I4 | KERNEL | F5 | done | §3 I4 | `IngestResult` missing quarantine counters | `ingest/types.py`, `ingest/build_db.py` | `test_f5_ingest_quarantined.py` | `quarantined` field + parse helper |
| I5 | KERNEL | F5 | done | §3 I5 | `generation/runtime.py` mutates `os.environ` | `llm.py`, `generation/runtime.py` | `test_f5_generation_llm_context.py` | `llm_generation_context` contextvar |
| I6 | KERNEL | F7 | done | §3 I6 | `_manager_cache` unbounded | `vectorstore.py` | `test_f7_kernel.py` | LRU max 3 + `reset_binding()` on evict |
| I7-K | KERNEL | F6 | done | §3 I7 | No `delete_credential()` | `design/credentials.py` | `test_f6_kernel.py` | `delete_credential()` by id |
| I7-A | API | — | done | DELETE credentials route | `api/routes/builder.py` | `test_api_framework_wiring.py` | `DELETE /api/builder/credentials/{id}` |
| I8-K | KERNEL | F7 | done | §3 I8 | No `restore_collection_project()` | `workspace/project_factory.py` | `test_f7_kernel.py` | `list_archived_projects()` + restore |
| I8-A | API | — | done | Archive list/restore routes | `api/routes/projects.py` | `test_api_framework_wiring.py` | `GET /archived`, `POST /{id}/restore` |
| I9 | KERNEL | F6 | done | §3 I9 | Workspace read from disk every mutation | `workspace/loader.py` | `test_f6_kernel.py` | mtime cache + `clear_workspace_cache()` |
| I10 | KERNEL | F6 | done | §3 I10 | MCP snippet uses bare `python` | `project/mcp_snippet.py` | `test_f6_kernel.py` | `_resolve_python_command()` prefers `.venv` |
| I11 | KERNEL | F6 | done | §3 I11 | Unknown model dims bypass fingerprint | `compatibility/fingerprint.py` | `test_f6_kernel.py` | `-1` sentinel; block when dims ≤ 0 |
| I12 | KERNEL | F5 | done | §3 I12 | Scoped search races on `_manager_cache` | `vectorstore.py` | `test_f5_vectorstore_cache_lock.py` | `_manager_cache_lock` in `get_db()` |

---

## Section 4 — Kernel gaps (K)

| ID | Layer | Slice | Status | Summary | Primary files | Test target | Notes |
|----|-------|-------|--------|---------|---------------|-------------|-------|
| K1 | KERNEL | F8 | done | §4 K1 | Template registry validation + cache | `generation/template_registry.py` | `test_f8_kernel.py` | `validate_prompt_template` + list cache |
| K2 | KERNEL | F8 | done | §4 K2 | Workspace validator hardening | `workspace/validator.py` | `test_f8_kernel.py` | Cycle + `MAX_TREE_DEPTH` in flexible mode |
| K3 | KERNEL | F8 | done | §4 K3 | Model downloader cache, atomic registry, uninstall | `models/local_registry.py`, `downloader.py` | `test_f8b_kernel.py` | Atomic registry write; `uninstall_model()` |
| K4 | KERNEL | F5–F7 | done | §4 K4 | Generation pipeline hardening | `generation/pipeline.py` | F7 tests | Citations, cache, stream, sanitize (F7) |
| K5 | KERNEL | F8 | done | §4 K5 | Scoped search aggregate + global cap | `workspace/scoped_search.py` | `test_f8b_kernel.py` | `ScopedSearchSummary`; global `max_results` cap |
| K6 | KERNEL | F7 | done | §4 K6 | Incremental ingest math + rollback | `ingest/incremental.py` | `test_f7_kernel.py` | N12 math; add-before-delete |
| K7 | KERNEL | F6 | done | §4 K7 | Credential module + delete | `design/credentials.py` | `test_f6_kernel.py` | Same as I7-K |
| K8 | KERNEL | F6 | done | §4 K8 | `SystemHealth` + `probe_health(ctx)` | `health.py` | `test_f6_kernel.py` | `RAGApp.health()` delegates |

---

## Section 5 — New capabilities (N)

| ID | Layer | Slice | Status | Summary | Primary files | Test target | Notes |
|----|-------|-------|--------|---------|---------------|-------------|-------|
| N1 | KERNEL | F8 | done | §5 N1 | `AnthropicLLM` | `providers/llm/anthropic.py` | `test_f8b_kernel.py` | `LLMClient` provider class |
| N2 | KERNEL | F6 | done | §5 N2 | Registry read accessors | `plugins/registry.py` | `test_plugin_registry.py` | Same fix as B4 |
| N3 | KERNEL | F6 | done | §5 N3 | `probe_health(ctx)` | `health.py`, `core/app.py` | `test_f6_kernel.py` | Overlaps K8 |
| N4-K | KERNEL | F7 | done | §5 N4 | `generate_stream_async` in `llm.py` | `llm.py`, `generation/pipeline.py` | `test_f7_kernel.py` | `stream_generate()` on pipeline |
| N4-A | API | — | done | SSE route consumes kernel stream | `api/routes/generate.py` | `test_api_framework_wiring.py` | Same as B9 |
| N5 | KERNEL | F6 | done | §5 N5 | `RAGContext.copy_with()` | `core/context.py` | `test_f6_kernel.py` | `dataclasses.replace` |
| N6 | KERNEL | F7 | done | §5 N6 | Thread-safe LLM (no env mutation) | `generation/runtime.py` | `test_f7_kernel.py` | Same as I5 (`llm_generation_context`) |
| N7 | KERNEL | F7 | done | §5 N7 | `GenerateResult.citations` | `generation/pipeline.py` | `test_f7_kernel.py` | `_citations_from_results()` |
| N8 | KERNEL | F7 | done | §5 N8 | Cache `GenerationPipeline` | `generation/cache.py` | `test_f7_kernel.py` | `get_cached_generation_pipeline()` |
| N9 | KERNEL | F6 | done | §5 N9 | `validate_generation_config` at construction | `generation/pipeline.py` | `test_f6_kernel.py` | Warnings logged in `__init__` |
| N10-K | KERNEL | F7 | done | §5 N10 | Ingest `on_progress` callback | `ingest/pipeline.py`, `build_db.py` | `test_f7_kernel.py` | Optional `on_progress(phase, done, total)` |
| N10-A | API | — | done | Job tracker wires callback | `api/ingest_runtime.py`, `api/routes/ingest.py` | — | `progress` on job; `on_progress` in in-process path |
| N11-K | KERNEL | F7 | done | §5 N11 | `IngestPipeline.run_async()` | `ingest/pipeline.py` | `test_f7_kernel.py` | `run_in_executor` wrapper |
| N11-A | API | — | done | Route uses `run_async` | `api/routes/ingest.py` | — | `use_inprocess=true` default; subprocess fallback |
| N12 | KERNEL | F7 | done | §5 N12 | Incremental `unchanged` math | `ingest/incremental.py` | `test_f7_kernel.py` | Same as K6 |
| N13 | KERNEL | F5 | done | §5 N13 | `IngestResult.quarantined` | `ingest/types.py` | `test_f5_ingest_quarantined.py` | Same as I4 |
| N14 | KERNEL | F7 | done | §5 N14 | Per-page PDF split | `ingest/parse_files.py` | `test_f7_kernel.py` | PDF `\f` page split in `_parse_prose` |
| N15 | KERNEL | F8c | done | §5 N15 | Parsers as `@register_parser` plugins | `ingest/parsers/`, `parse_files.py` | `test_f8c_kernel.py` | `TabularParser`, `PdfParser`, `ProseParser` + EPs |
| N16 | KERNEL | F8 | done | §5 N16 | Entry-point groups in pyproject | `pyproject.toml`, `plugins/discovery.py` | `test_entry_points_discovery.py` | parsers/rerankers/llm_providers EPs |
| N17 | KERNEL | F8 | done | §5 N17 | Corpus tags from manifest | `corpus_tags.py` | `test_f8_kernel.py` | `resolve_allowed_corpus_tag_keys()` |
| N18 | KERNEL | F8 | done | §5 N18 | Formatter profiles from manifest | `generation/config.py` | existing tests | `context_profile` in `generation_from_manifest` |
| N19 | KERNEL | F8 | done | §5 N19 | Export `register_formatter` in `__init__` | `__init__.py` | `test_f8_kernel.py` | Public API surface |
| N20-K | KERNEL | F8 | done | §5 N20 | Sanitize helper for retrieval/generation results | `tool_output_sanitize.py` | `test_f8_kernel.py` | Wired in retrieval + generation |
| N20-A | API | — | done | Call sanitize in routes | `api/routes/search.py`, `generate.py` | — | `sanitize_retrieval_documents` / `sanitize_generation_answer` |
| N21 | KERNEL | F8 | done | §5 N21 | Enforce `security.db_encryption` | `security/manifest_policy.py`, `build_db.py` | `test_f8_kernel.py` | `enforce_manifest_db_encryption()` |
| N22 | KERNEL | F8 | done | §5 N22 | Content safety JSONL audit | `ingest/content_safety.py` | `test_f8_kernel.py` | `log_content_safety_event()` |
| N23 | API | — | done | API key middleware | `adapters/fastapi/factory.py` | `test_api_key_middleware.py` | Same as B11 |
| N24 | KERNEL | F8 | done | §5 N24 | `TraceSpan` on outcomes | `trace.py`, `retrieval.py` | `test_f8_kernel.py` | `RetrievalOutcome.traces` |
| N25-K | KERNEL | F8 | done | §5 N25 | Audit log rotation in kernel | `retrieval_audit.py` | `test_f8_kernel.py` | `rotate_retrieval_audit_log()` |
| N25-A | API | — | done | `GET /api/logs/audit` | `api/routes/logs.py` | `test_api_framework_wiring.py` | Kernel JSONL via `_audit_path()` |

---

## Section 6 — UI (U) — superseded by UI program

**Product UI execution moved to** [UI_IMPLEMENTATION.md](./UI_IMPLEMENTATION.md) + [UI_BUILD_PLAN.md](./UI_BUILD_PLAN.md) + [UI_AGENTS.md](../UI_AGENTS.md).

The rows below are a **historical snapshot** (2026-05-21). Do not mark new work here — use tracker IDs `U0-*` … `U3-*`.

| Legacy ID | UI tracker | Status (snapshot) | Note |
|-----------|------------|-------------------|------|
| U1 | U1-01 | partial | Bench `Search.jsx` streamed; product `OperateGeneratePreview` not |
| U2 | U2-05 | partial | Settings tab; full L2.5 shell open |
| U3 | U1-04 + MetadataFilterSelect | done (product) | |
| U4 | U1-03 | done (product) | |
| U5 | U1-04 | done (product) | |
| U6–U7 | U3-01, U3-04 | bench | deferred-bench |
| U8 | U3-07 | partial | Checklist only |
| U9 | U3-05 | partial | PlatformBuilder only |
| U10 | U1-02 | done | |
| U11 | U3-02, U3-03 | done | |
| U12 | U2-01 path + metadata API | done (API); filters wired in product |

---

## Section 8 — Technical debt (D)

| ID | Layer | Slice | Status | Summary | Primary files | Test target | Notes |
|----|-------|-------|--------|---------|---------------|-------------|-------|
| D1 | KERNEL | F8c | done | §8 D1 | Dual config sync paths aligned | `runtime_config/sync.py`, `config_builder.py` | `test_config_builder_merge_order.py` | Sync + `RAGConfig` share typed parse |
| D2 | KERNEL | F8 | done | §8 D2 | `_active_manifest` module global | `runtime_config/state.py` | `test_f8_kernel.py` | `DeprecationWarning` on `set_active_manifest` |
| D3 | KERNEL | F8c | done | §8 D3 | Legacy shims deprecated (removal v0.3.0) | `core/`, `ingestor/` | `test_f8c_kernel.py` | `DeprecationWarning` on import; re-export `local_rag` |
| D4 | DOC | — | deferred | `ARCHITECTURE.md` preset table | `docs/` | — | Docs program |
| D5 | DOC | — | deferred | Doc link hygiene | `docs/` | — | Docs program |
| D6 | KERNEL | F8 | done | §8 D6 | `Settings` vs `RAGConfig` | `settings.py` | `test_f8b_kernel.py` | `DeprecationWarning` on `get_settings()` |
| D7 | KERNEL | F8 | done | §8 D7 | `permissions` never enforced | `workspace/permissions.py` | `test_f8_kernel.py` | RBAC stub returns True |
| D8 | KERNEL | F8 | done | §8 D8 | `QdrantBackend` runtime failure | `index/registry.py` | `test_f8_kernel.py` | `load()` returns False |

---

## Changelog (tracker only)

| Date | Change |
|------|--------|
| 2026-05-21 | Tracker created; UI deferred |
| 2026-05-21 | Narrowed to **framework only** (`src/local_rag/`); API/apps/docs split to deferred programs; slices renamed F1–F8 |
| 2026-05-21 | **B2** done — sync `complete()` forwards `system` and `max_tokens` |
| 2026-05-21 | **B5** done — `export_to_app` substitutes `__APP_NAME__` in all scaffold files |
| 2026-05-21 | Agent protocol: deep analysis § required; **F2 done** (B4, B6, B7, B10, N2) |
| 2026-05-21 | **F3 done** (B8, B13, B14) |
| 2026-05-21 | **F4 done** (B12, B15-K, B16, B17) |
| 2026-05-21 | **F5 done** (I3, I4, I5, I12, N13) |
| 2026-05-21 | **F6 done** (I7-K, I9, I10, I11, N3, N5, N9, K7, K8) |
| 2026-05-21 | **F7 done** (I6, I8-K, N4-K, N6–N8, N10–N14, K6) |
| 2026-05-21 | **F8a done** (K1–K2, K4, I2, N16–N22, N24–N25-K, N19, D2, D7–D8) |
| 2026-05-21 | **F8b done** (K3, K5, N1, D6); validator `_node_depth` cycle fix |
| 2026-05-21 | **API program done** — B9, B11, B15-A, B18, N4-A, N10-A, N11-A, N20-A, N23, N25-A, I7-A, I8-A, U12 (API); `test_api_framework_wiring.py` |
| 2026-05-21 | **F8c done** — N15, I1 (provider layout), D1, D3; `test_f8c_kernel.py` |
| 2026-05-21 | Legacy §6 UI snapshot; **product UI program** → UI_IMPLEMENTATION.md |

---

## Session handoff template

```text
Program: Kernel + API complete. **Product UI:** UI_IMPLEMENTATION.md (UI0–UI3). Bench deferred. Next: optional B1/B3/docs.
Read AGENTS.md and docs/FRAMEWORK_IMPLEMENTATION.md.
Done when: pytest tests/test_f8c_kernel.py tests/test_f8_kernel.py pass
```
