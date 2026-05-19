# Changelog

## Unreleased

- **RAG Studio** enterprise wizard: Search Stacks, project manifests, in-wizard upload/index
- `local_rag.compatibility` engine (validate, fingerprint, STACK_SWITCH, RERANK_RESTART)
- Project-scoped ingest staging + fingerprint hook after ingest
- APIs: projects CRUD, duplicate, preview, troubleshoot, MCP snippet, IT manifest
- Docs: [RAG_STUDIO.md](docs/RAG_STUDIO.md), [RAG_STUDIO_IT.md](docs/RAG_STUDIO_IT.md)

## 0.1.0

- Package `local_rag` with `src` layout and `pip install -e .`
- `RetrievalEngine`, `IngestPipeline`, MCP adapter factory
- RFP reference app under `apps/rfp/`
- `local-rag` CLI: `init`, `ingest`, `status`
- Security baseline: log redaction, audit, optional DB encryption
- Deprecated `core/` and `ingestor/` re-export shims
- `Settings` (pydantic-settings), `create_bench_app` FastAPI factory
- Index split: `embedding_functions`, `bm25_store`, `fusion`, `types`
- Integration test for retrieval pipeline (mocked index)
