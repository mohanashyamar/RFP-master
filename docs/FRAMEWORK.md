# Local RAG Framework

`local_rag` is the internal platform package for hybrid retrieval (Chroma + BM25 + RRF + rerank). Product teams own documents, prompts, and deployment; the framework team owns retrieval, ingest, security hooks, and adapters.

## Layout

- `src/local_rag/` — SDK (install with `pip install -e .`)
- `apps/rfp/` — reference product (MCP tools, RFP prompts, synonyms)
- `examples/minimal/` — smallest neutral MCP KB
- `templates/app/` — scaffold source for `local-rag init`

## Golden path

1. `pip install -e .`
2. `local-rag init my-kb`
3. Add files under `apps/my-kb/data/`
4. `local-rag ingest --path apps/my-kb/data`
5. Point Claude Desktop at `apps/my-kb/mcp_server.py`

## Public API

- `RetrievalEngine.from_env().bootstrap()` then `.search()` / `.format_context()`
- `RetrievalEngine.from_settings(Settings(...))` for tests and multi-tenant setups
- `IngestPipeline.from_env().run(files, clean_first=...)`
- `local_rag.adapters.mcp.create_mcp_server(...)`
- `local_rag.adapters.fastapi.create_bench_app(...)` for REST bench surfaces

## Deployment (RAM)

Embedding and rerank models load **once per process**. For laptops with limited RAM:

- Run **either** the MCP server **or** the FastAPI bench API in production — not both on the same machine unless you accept ~2× model memory.
- Use `python app.py start --api` or MCP only for day-to-day work.

See [ADOPTION.md](ADOPTION.md), [EXTENDING.md](EXTENDING.md), and [RAG_STUDIO.md](RAG_STUDIO.md) for the enterprise wizard.
