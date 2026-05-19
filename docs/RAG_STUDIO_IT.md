# RAG Studio — IT deployment guide

Enterprise operators use this guide to choose Search Stacks and deployment targets.

## UI surfaces

| Surface | URL (dev) | Build | Audience |
|---------|-----------|-------|----------|
| **RAG Studio** (product) | `http://127.0.0.1:3000` | `npm run build` (product only) | End users, operators |
| **Optimization bench** (internal) | `http://127.0.0.1:3001/bench.html` | `npm run build:bench` (optional) | Backend team tuning retrieval |

**Dev:** `python app.py` starts product UI, bench UI, API, and MCP in one command.  
**Production (later):** ship product build only; use `--no-bench-ui` / `--no-mcp` or split launchers.

## Search quality tiers

| Tier | Label | Typical deployment | RAM guidance |
|------|-------|-------------------|--------------|
| `standard` | Standard | Shared workstation, large corpora | 8 GB+ recommended |
| `balanced` | Balanced (default) | Most knowledge bases | 8 GB+ recommended |
| `high` | High quality | Dedicated search server or GPU node | 12 GB+ recommended |

Capability warnings on the setup machine are **informational only** — they never block tier selection.

## Paths (per project)

```
projects/<project_id>/
  kb.project.yaml
  .env
  data/
  uploads/          # staging until indexed
  vector_db/        # Chroma + BM25
```

## Workstation vs search server

| Profile | Run | Notes |
|---------|-----|-------|
| Workstation | API **or** MCP, not both with full models | Use `balanced` or `standard` |
| Search server | API + larger models | Use `high`; provision GPU optional |
| VDI | Same as workstation | Prefer `standard` if RAM is limited |

## Apply and restart

- **Apply** writes project `.env` and syncs the active bench root `.env`.
- **Embedding / stack change** → rebuild index (`clean_first` ingest).
- **Rerank-only change** → restart API process (no rebuild).

## MCP export

Use **Copy MCP connection** in RAG Studio Step 5, or export `apps/<name>/` and point Claude Desktop at `mcp_server.py`.

## Manifest (operators)

Collapsed **IT manifest** panel in RAG Studio shows `kb.project.yaml` content. Full schema: [RAG_STUDIO.md](RAG_STUDIO.md).

## Logging (support)

| File | Contents |
|------|----------|
| `logs/app.log` | Launcher (`phase=launcher`), API bootstrap, ingest, RAG Studio apply/stack events |
| `logs/projects/<project_id>.log` | Per–knowledge-base log after **Apply** (2 MB rotate, 2 backups) |

Live logs in the UI **LogPanel** include optional `project_id` and `phase` on each line; filter by knowledge base when multiple projects are active.

Startup (`python app.py`) streams API stdout during model load. If health does not pass within 120s, check `logs/app.log` for embedding/reranker errors.
