# Framework gap matrix (code-derived)

> Living tracker of gaps found by inspecting `src/local_rag/`, `api/`, and `tests/`.
> Updated when remediation phases land. **Source of truth: code**, not requirement docs.

| ID | Area | Status | Evidence | Remediation |
|----|------|--------|----------|-------------|
| G01 | Dual vector storage | **mitigated** | `resolve_vector_index_for_project` — [`org/storage.py`](../src/local_rag/org/storage.py); `org_uses_unified_store` — [`org/runtime.py`](../src/local_rag/org/runtime.py) | Phase 1: `vector_storage_report`, bootstrap warnings |
| G02 | Org optional at kernel | **fixed** | `require_org_id()`, `assert_project_in_org`, `assert_node_in_org` — [`org/isolation.py`](../src/local_rag/org/isolation.py) | Phase 2 |
| G03 | Ingest registry API-only | **fixed** | `mark_ingest_started` — [`ingest/running_registry.py`](../src/local_rag/ingest/running_registry.py); wired in [`ingest/pipeline.py`](../src/local_rag/ingest/pipeline.py) | Phase 3 |
| G04 | Two health models | **mitigated** | `probe_health` exported; `/api/health` calls probe when no `RAGApp` — [`api/routes/health.py`](../api/routes/health.py), `tests/test_platform_parts_a_e.py` | — |
| G05 | Scoped search dead params | **mitigated** | Params reserved in `execute_scoped_search` — [`workspace/scoped_search.py`](../src/local_rag/workspace/scoped_search.py) | Implement fan-out later if needed |
| G06 | Empty scope status | **mitigated** | `status="empty_scope"` when no `project_ids` — [`workspace/scoped_search.py`](../src/local_rag/workspace/scoped_search.py) | Phase 2 |
| G07 | Silent purge on delete | **mitigated** | `purge_project_chunks` raises — [`org/metadata_ops.py`](../src/local_rag/org/metadata_ops.py) | Phase 2 |
| G08 | clean_first not atomic | **mitigated** | backup swap in [`ingest/chroma_persist.py`](../src/local_rag/ingest/chroma_persist.py) | Phase 3 |
| G09 | Plugin duplicate registration | **fixed** | `DuplicatePluginError`; idempotent `load_plugins()` — [`plugins/discovery.py`](../src/local_rag/plugins/discovery.py) | Query expander contract still open |
| G16 | Typed ingest/retrieval/generation errors | **mitigated** | `generation_error` status — [`generation/status.py`](../src/local_rag/generation/status.py); `tests/test_generation_parts_a_e.py` | Query expander contract still open |
| G17 | Manifest / model integrity | **mitigated** | `ManifestVersionTooNew`, `ModelIntegrityError` — [`project/migrate.py`](../src/local_rag/project/migrate.py), [`models/local_registry.py`](../src/local_rag/models/local_registry.py) | Auto-migration still open |
| G18 | Scoped search scope_not_found | **fixed** | `execute_scoped_search(..., scope_node_id=)` — [`workspace/scoped_search.py`](../src/local_rag/workspace/scoped_search.py) | API maps to 404 |
| G19 | CLI ingest summary | **fixed** | `local-rag ingest` prints `IngestResult` breakdown — [`cli/main.py`](../src/local_rag/cli/main.py) | Universal `--json` still open |
| G10 | Qdrant stub | **open** | [`index/registry.py`](../src/local_rag/index/registry.py) L14–28 | Blocked in design validator |
| G11 | RBAC stub | **open** | [`workspace/permissions.py`](../src/local_rag/workspace/permissions.py) | Post-MVP |
| G12 | Generation not public | **fixed** | [`__init__.py`](../src/local_rag/__init__.py) exports | Phase 4 |
| G13 | CLI thin | **fixed** | [`cli/main.py`](../src/local_rag/cli/main.py) search/generate/validate | Phase 4 |
| G14 | Dimension pre-write + load | **fixed** | Pre-write — [`ingest/dimension_guard.py`](../src/local_rag/ingest/dimension_guard.py); load raises `DimensionMismatch` — [`vectorstore/chroma_binding.py`](../src/local_rag/vectorstore/chroma_binding.py) | — |
| G20 | API ingest double-lock | **fixed** | Single registry owner — [`ingest/pipeline_scope.py`](../src/local_rag/ingest/pipeline_scope.py); API uses [`_run_pipeline_sync`](../api/ingest_runtime.py) | Iter 1 |
| G21 | Subprocess ingest drift | **fixed** | API/bench call `IngestPipeline` in-process | Iter 1 |
| G22 | Basename source collisions | **fixed** | [`ingest/source_key.py`](../src/local_rag/ingest/source_key.py); connector preserves paths | Iter 1 |
| G23 | Ingest production gaps | **fixed** | BM25 incremental/full policy, cancel, connectors — `tests/test_ingest_pipeline_complete.py` | — |
| G24 | Delete-before-add data loss | **fixed** | Add-then-delete — [`ingest/incremental_transaction.py`](../src/local_rag/ingest/incremental_transaction.py) | — |
| G25 | Cancel leaves BM25 stale | **fixed** | Cancel path rebuilds BM25 — [`ingest/build_db.py`](../src/local_rag/ingest/build_db.py) | — |
| G26 | Basename chunk collision | **fixed** | Canonical `source_key` only by default — [`ingest/source_key.py`](../src/local_rag/ingest/source_key.py) | `INGEST_LEGACY_BASENAME_SOURCE_KEYS` for migration |
| G27 | Missing content_hash silent drop | **fixed** | Reject/warn — [`ingest/incremental.py`](../src/local_rag/ingest/incremental.py) | — |
| G28 | Sweep vs ingest_state drift | **fixed** | Prune hashes on sweep — [`ingest/sweep.py`](../src/local_rag/ingest/sweep.py), [`ingest/file_state.py`](../src/local_rag/ingest/file_state.py) | — |
| G29 | Worker ingest config drift | **fixed** | `config_to_worker_dict` — [`ingest/worker.py`](../src/local_rag/ingest/worker.py) | — |
| G30 | Ingest operator gaps | **mitigated** | Dry-run API, atomic BM25 write, model metadata, paginated sweep | See [`ingest/build_db.py`](../src/local_rag/ingest/build_db.py) |
| G31 | `require_org_id` only in pipeline | **fixed** | Guard in [`ingest/build_db.py`](../src/local_rag/ingest/build_db.py) | — |
| G32 | Duplicate `content_hash` ghost chunks | **fixed** | Multi-ID map + excess pruning in [`ingest/incremental.py`](../src/local_rag/ingest/incremental.py) | — |
| G33 | Corpus tag merge overwrites LLM tags | **fixed** | Single merge in [`ingest/chunk_meta.py`](../src/local_rag/ingest/chunk_meta.py) | — |
| G34 | Revision marker on cancel | **fixed** | `bump_kb_revision_marker` on partial cancel | — |
| G35 | Cross-process ingest lock | **fixed** | [`ingest/ingest_lock.py`](../src/local_rag/ingest/ingest_lock.py) | — |
| G36 | File collection hardening | **fixed** | Size/empty/dedup in [`ingest/build_db_helpers.py`](../src/local_rag/ingest/build_db_helpers.py) | — |
| G37 | Non-atomic ingest_state | **fixed** | Versioned JSON + tmp/replace in [`ingest/file_state.py`](../src/local_rag/ingest/file_state.py) | — |
| G38 | Truncated file hash (48-bit) | **fixed** | Full SHA-256 in [`ingest/chunking.py`](../src/local_rag/ingest/chunking.py) | — |
| G39 | BM25 HMAC key separation | **fixed** | `SMARTD_BM25_HMAC_KEY` / derived key in [`index/bm25_store.py`](../src/local_rag/index/bm25_store.py) | — |
| G40 | Connector staging / result | **fixed** | [`ingest/connectors/base.py`](../src/local_rag/ingest/connectors/base.py) returns result, sweep default | — |
| G15 | apps/rfp API coupling | **open** | [`api/main.py`](../api/main.py) L17 | Decouple synonyms to entry point |
| G41 | Retrieval contract doc | **fixed** | [`docs/RETRIEVAL_PIPELINE.md`](RETRIEVAL_PIPELINE.md) | — |
| G42 | Scoped multi-collection `project_id` | **fixed** | `SearchResult.project_id` from metadata — [`workspace/scoped_search.py`](../src/local_rag/workspace/scoped_search.py) | — |
| G43 | Scoped `kb_not_ready` vs `retrieval_error` | **fixed** | Scoped path uses `kb_not_ready` when store not loaded | — |
| G44 | Rerank `PluginContractViolation` | **fixed** | [`retrieval/__init__.py`](../src/local_rag/retrieval/__init__.py) `_validate_rerank_results` | — |
| G45 | BM25 missing / stale metadata | **fixed** | Vector-only search; `bm25_stale` on `RetrievalMetadata` | — |
| G46 | Generate on `kb_not_ready` | **fixed** | [`generation/pipeline.py`](../src/local_rag/generation/pipeline.py), scoped generate | — |

## Acceptance probes (CI)

See [`tests/test_kernel_completeness.py`](../tests/test_kernel_completeness.py), [`tests/test_framework_gaps.py`](../tests/test_framework_gaps.py), [`tests/test_ingest_pipeline_complete.py`](../tests/test_ingest_pipeline_complete.py), and [`tests/test_retrieval_parts_a_e.py`](../tests/test_retrieval_parts_a_e.py).
