# Framework implementation

Kernel code lives in `src/local_rag/`.

- Manifest source of truth: `kb.project.yaml`, loaded by `local_rag.project.loader` and applied with `apply_project()` / `validate_project()`.
- Dense backends: Chroma, pgvector, and Qdrant. Filter translation lives in `src/local_rag/index/filters_*.py`.
- BM25 is the sparse sidecar in `src/local_rag/index/bm25_store.py`.
- Retrieval orchestration is `local_rag.retrieval`. Generation is `local_rag.generation`.
- API routes in `api/` call kernel services. They do not reimplement retrieval.
