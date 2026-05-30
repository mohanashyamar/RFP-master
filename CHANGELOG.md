# Changelog

## 0.2.0 — Framework conversion

### Added

- `local_rag.contracts` — stable Protocol surface for embeddings, vector store, reranker, LLM, parsers, etc.
- `local_rag.core` — frozen `RAGConfig`, `RAGContext`, `RAGApp` lifecycle
- `local_rag.runtime.bootstrap` — explicit `bootstrap_runtime()` (no import-time config merge)
- `local_rag.index.operations` — kernel API for delete/count/reload (no Chroma handles in `api/routes`)
- `local_rag.plugins` — decorator + entry point registration

### Changed

- `import local_rag.config` no longer reloads env/manifest automatically
- FastAPI `create_api_app` (formerly `create_bench_app`) uses `RAGApp.startup()` / `shutdown()`
- `RetrievalEngine`, `IngestPipeline`, `GenerationPipeline` accept injectable `RAGContext`
- `vectorstore.db` is a deprecated proxy over `get_db()`

### Migration

1. Call `bootstrap_runtime()` or `RAGApp().startup()` before `RetrievalEngine.bootstrap()`.
2. Replace `vectorstore.db._collection` in product code with `local_rag.index.operations` or pipelines.
3. Prefer `from local_rag import RAGApp, RAGConfig, RetrievalEngine` for new integrations.

Breaking removals planned in **0.3.0** (deprecated paths will raise).
