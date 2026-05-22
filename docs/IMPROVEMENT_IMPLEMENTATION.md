# Improvement plan — implementation tracker

**Purpose:** Execution source of truth for `docs/IMPROVEMENT_PLAN.md`.  
**Scope:** Cross-cutting fixes in **`api/`**, **`src/local_rag/`**, **`apps/`**, and **`tests/`** (full product stack).  
**Not duplicated here:** Framework-kernel-only rows already tracked in [FRAMEWORK_IMPLEMENTATION.md](./FRAMEWORK_IMPLEMENTATION.md) — cite **Framework ID** when the same bug was fixed there; re-verify improvement-specific acceptance either way.  
**Reference:** [IMPROVEMENT_PLAN.md](./IMPROVEMENT_PLAN.md) (analysis + fix steps; may drift — re-verify every slice).

**Last program update:** 2026-05-21 (I5 done: P3-01 … P3-06)

---

## How to use this file

1. Pick **1–3 IDs** from the active **improvement slice** (I1–I5); do not mix unrelated areas in one PR.
2. Read the **Plan §** for each ID in [IMPROVEMENT_PLAN.md](./IMPROVEMENT_PLAN.md) before coding.
3. Set status to `in-progress`, then **re-verify in code** (file:line + call chain). Update **Evidence** and **Plan §**.
4. Add or extend a **test** under `tests/` that fails before the fix (route test, kernel test, or integration as listed).
5. Mark `done` only when tests pass and Evidence cites the fix.
6. If the plan claim is wrong, mark `obsolete` and note why in **Notes**.
7. If [FRAMEWORK_IMPLEMENTATION.md](./FRAMEWORK_IMPLEMENTATION.md) already marks the same fix `done`, still run the **Improvement plan** acceptance step (e.g. timing-safe compare, not only “middleware wired”).

### Status values

| Status | Meaning |
|--------|---------|
| `unverified` | Not re-checked since tracker creation |
| `verified-open` | Confirmed in code; fix not shipped |
| `in-progress` | Active branch / session |
| `done` | Fixed + tested |
| `obsolete` | Analysis wrong or superseded |
| `wontfix` | Explicitly declined |

---

## Active program: improvement plan (full stack)

### Improvement slice order (I1–I5)

| Slice | IDs | Goal |
|-------|-----|------|
| **I1** | P0-01 … P0-04 | API security + runtime (key timing, search empty KB, HTTPException detail, ingest job lock) |
| **I2** | P0-05 … P0-09 | Kernel + apps blocking (LLM factory, vectorstore reload, MCP bootstrap, BM25 key) |
| **I3** | P1-01 … P1-07 | Contracts, cloud keys, config sync, templates, CORS, upload limit, docs exposure |
| **I4** | P2-01 … P2-12 | Cache, config dead code, formatters, paths, timeouts, audit, reranker, deploy hooks |
| **I5** | P3-01 … P3-06 | E2E tests, protocol conformance, route order, thread safety, ingest IDs, batch size |

**Start with I1.** Complete P0 before any P1. Skip rows marked `done` or `obsolete`.

### Plan § map (required on every `done` row)

| IDs | Section in [IMPROVEMENT_PLAN.md](./IMPROVEMENT_PLAN.md) |
|-----|----------------------------------------------------------|
| P0-01 … P0-09 | P0 — Blocking (per `### P0-nn`) |
| P1-01 … P1-07 | P1 — High (per `### P1-nn`) |
| P2-01 … P2-12 | P2 — Medium (per `### P2-nn`) |
| P3-01 … P3-06 | P3 — Technical debt (per `### P3-nn`) |

### Overlap with framework tracker (informational)

| Improvement ID | Framework ID | Note |
|----------------|--------------|------|
| P0-01 | B11 | Middleware wired; timing-safe compare still required |
| P0-06 | B16 | Same `db.load()` vs `self.load()` |
| P0-09 | B17 | B17 addressed JSON sidecar; dev key fallback is separate |
| P2-07 | N25-K | Kernel audit rotation; plan also targets per-event cost |
| P2-08 | B14 | Micro-batching done; `is_ready()` logic may still be open |
| P3-04 | I5 / N6 | Generation thread-safety; `_active` global is additional |

---

## P0 — Blocking

| ID | Layer | Slice | Status | Plan § | Summary | Primary files | Test target | Notes |
|----|-------|-------|--------|--------|---------|---------------|-------------|-------|
| P0-01 | API | I1 | done | P0 P0-01 | API key constant-time compare | `api/middleware/api_key.py` | `test_api_key_middleware.py` | `_api_keys_match` + `hmac.compare_digest` |
| P0-02 | API | I1 | done | P0 P0-02 | Empty KB `SearchResponse` has `status`/`message` | `api/routes/search.py` | `test_api_framework_wiring.py` | `status=empty_kb` early return |
| P0-03 | API | I1 | done | P0 P0-03 | `HTTPException(detail=dict)` → JSON string | `builder.py`, `projects.py` | `test_api_framework_wiring.py` | `json.dumps` on apply blocking |
| P0-04 | API | I1 | done | P0 P0-04 | Ingest job state race | `api/ingest_runtime.py` | existing ingest tests | `run_ingest_job(..., lock=)` + `with lock` |
| P0-05 | KERNEL | I2 | done | P0 P0-05 | LLM factory from `llm_provider` | `providers/llm/factory.py`, `context_builder.py` | `test_llm_factory.py`, `test_context_builder_providers.py` | `build_llm_provider(config.models.llm_provider)` |
| P0-06 | KERNEL | I2 | done | P0 P0-06 | Stale Chroma reload uses `self.load()` | `vectorstore.py` | `test_vectorstore_stale_reload.py` | `_search_collection_unlocked` |
| P0-07 | KERNEL | I2 | obsolete | P0 P0-07 | Duplicate `user` in `generate_async` | `providers/llm/*.py` | — | Uses `user_message=`; no duplicate kwarg |
| P0-08 | APPS | I2 | done | P0 P0-08 | MCP `__main__` exits when bootstrap fails | `apps/test/mcp_server.py`, `templates/app/mcp_server.py` | `test_mcp_test_server_startup.py` | `search_knowledge` `and` is correct; fixed startup |
| P0-09 | KERNEL | I2 | done | P0 P0-09 | BM25 key requires env or `LOCAL_RAG_DEV_MODE` | `index/bm25_store.py` | `test_bm25_hmac_key.py` | Raises `RuntimeError` without key |

---

## P1 — High

| ID | Layer | Slice | Status | Plan § | Summary | Primary files | Test target | Notes |
|----|-------|-------|--------|--------|---------|---------------|-------------|-------|
| P1-01 | KERNEL | I3 | done | P1 P1-01 | `@runtime_checkable` on all contracts | `contracts/*.py` | `test_contracts_runtime_checkable.py` | Stub-only tests (no HF load) |
| P1-02 | KERNEL | I3 | done | P1 P1-02 | Gemini key in `x-goog-api-key` header | `cloud/embeddings/gemini.py` | `test_gemini_embeddings_auth.py` | |
| P1-03 | KERNEL | I3 | done | P1 P1-03 | Schema defaults aligned with sync | `settings_schema.py` | `test_settings_schema_defaults.py` | overlap 64, MCP true |
| P1-04 | KERNEL | I3 | done | P1 P1-04 | Missing `general-qa` → `RuntimeError` | `generation/template_registry.py` | `test_template_registry_general_qa.py` | |
| P1-05 | API | I3 | done | P1 P1-05 | CORS from `CORS_ALLOWED_ORIGINS` | `adapters/fastapi/factory.py` | `test_fastapi_cors.py` | |
| P1-06 | API | I3 | done | P1 P1-06 | Upload size cap | `api/routes/ingest.py` | `test_ingest_upload_limit.py` | KB-scale unit tests |
| P1-07 | API | I3 | done | P1 P1-07 | Docs disabled outside dev mode | `factory.py`, `api_key.py` | `test_fastapi_docs_dev_mode.py`, `test_api_key_middleware.py` | |

---

## P2 — Medium

| ID | Layer | Slice | Status | Plan § | Summary | Primary files | Test target | Notes |
|----|-------|-------|--------|--------|---------|---------------|-------------|-------|
| P2-01 | KERNEL | I4 | done | P2 P2-01 | Generation pipeline LRU cache | `generation/cache.py` | `test_i4_improvements.py` | `GENERATION_PIPELINE_CACHE_MAX_SIZE` default 32 |
| P2-02 | KERNEL | I4 | done | P2 P2-02 | `RETRIEVAL_PRESET` merged via `apply_preset_to_updates` | `core/config_builder.py` | `test_i4_improvements.py` | |
| P2-03 | KERNEL | I4 | done | P2 P2-03 | `max_output_tokens` from config/env | `generation/config.py` | — | `_resolve_max_output_tokens` |
| P2-04 | KERNEL | I4 | done | P2 P2-04 | `compile_xml_context(profile_id=)` | `formatting/xml_delimited.py` | `test_i4_improvements.py` | |
| P2-05 | KERNEL | I4 | done | P2 P2-05 | Safe `project_id` for prompt paths | `generation/prompts.py` | `test_i4_improvements.py` | |
| P2-06 | KERNEL | I4 | done | P2 P2-06 | Enricher timeout + configurable tokens | `ingest/doc_enricher.py` | — | `ThreadPoolExecutor` + env |
| P2-07 | KERNEL | I4 | done | P2 P2-07 | Audit rotation throttled (5 min) | `retrieval_audit.py` | `test_i4_improvements.py` | |
| P2-08 | KERNEL | I4 | done | P2 P2-08 | CrossEncoder `is_ready()` fixed | `cross_encoder.py` | `test_i4_improvements.py` | |
| P2-09 | API | I4 | done | P2 P2-09 | Restart uses `sys.exit` not `os._exit` | `api/routes/config.py` | — | Preserves cleanup |
| P2-10 | APPS | I4 | done | P2 P2-10 | `describe_knowledge_base` MCP tool | `apps/rfp/mcp_server.py` | — | Wraps status tool |
| P2-11 | KERNEL | I4 | done | P2 P2-11 | Reranker preload under lock | `reranker.py` | — | Double-checked locking |
| P2-12 | API | I4 | done | P2 P2-12 | Configurable API key middleware class | `adapters/fastapi/factory.py` | — | `API_KEY_MIDDLEWARE_CLASS` |

---

## P3 — Technical debt

| ID | Layer | Slice | Status | Plan § | Summary | Primary files | Test target | Notes |
|----|-------|-------|--------|--------|---------|---------------|-------------|-------|
| P3-01 | TEST | I5 | done | P3 P3-01 | E2E ingest → retrieve | `tests/integration/test_e2e_ingest_retrieve.py` | opt-in `LOCAL_RAG_DEV_MODE=1` | `IngestPipeline` + `RetrievalEngine` |
| P3-02 | TEST | I5 | done | P3 P3-02 | Protocol conformance tests | `tests/test_protocol_conformance.py` | LLM + reranker isinstance | No HF weights loaded |
| P3-03 | API | I5 | done | P3 P3-03 | Route order probe vs models | `api/main.py`, `projects.py` | `test_i5_improvements.py` | `/api/projects/model-probe`; projects before models |
| P3-04 | KERNEL | I5 | done | P3 P3-04 | `_active` context not locked | `core/active_context.py` | `test_i5_improvements.py` | `threading.RLock` on get/set |
| P3-05 | KERNEL | I5 | done | P3 P3-05 | `chunk_idx = collection.count()` | `ingest/incremental.py` | `test_i5_improvements.py`, `test_f7_kernel.py` | UUID chunk ids |
| P3-06 | KERNEL | I5 | done | P3 P3-06 | `batch_size=10` hardcoded | `ingest/ingest_one_file.py` | `test_i5_improvements.py` | `config.INGEST_BATCH_SIZE` |

---

## Changelog (tracker only)

| Date | Change |
|------|--------|
| 2026-05-21 | Tracker created from IMPROVEMENT_PLAN.md; initial verification I1–I2 (P0-04 done, P0-07 obsolete) |
| 2026-05-21 | **I1 done** — P0-01 (`hmac.compare_digest`), P0-02 (`empty_kb` fields), P0-03 (`json.dumps` detail) |
| 2026-05-21 | **I2 done** — P0-05 (LLM factory), P0-06 (`self.load`), P0-08 (MCP startup exit), P0-09 (BM25 key guard) |
| 2026-05-21 | **I3 done** — P1-01 … P1-07; lightweight KB tests (no HF model load in contract tests) |
| 2026-05-21 | **I4 done** — P2-01 … P2-12; `test_i4_improvements.py` |
| 2026-05-21 | **I5 done** — P3-01 … P3-06; `test_i5_improvements.py`, `test_protocol_conformance.py`, opt-in E2E |

---

## Session handoff template

```text
Slice: I1 — P0-01, P0-02, P0-03
Program: Improvement plan (api + kernel + apps) — see IMPROVEMENT_AGENTS.md
Read docs/IMPROVEMENT_PLAN.md § for each ID before coding.
Done when: pytest tests/test_api_key_middleware.py tests/test_api_framework_wiring.py -q
```
