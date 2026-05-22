# RAG Studio — IT deployment guide

Enterprise operators use this guide to choose Search Stacks and deployment targets.

## UI surfaces

| Surface | URL (dev) | Build | Audience |
|---------|-----------|-------|----------|
| **Product UI** | `http://127.0.0.1:3000` | `npm run build` | Operators — **Libraries → Operate** (Index, test search) |
| **Optimization bench** | `http://127.0.0.1:3001/bench.html` | `npm run build:bench` (optional) | Internal — playground at `vector_db/_bench`, Model lab, benchmark |

Product indexes: `projects/<project_id>/vector_db`. Bench does **not** use project vector paths.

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
| `logs/app.log` | Launcher (`phase=launcher`), API bootstrap, product ingest, RAG Studio apply/stack events |
| `logs/projects/<project_id>.log` | Per–knowledge-base log after **Apply** (2 MB rotate, 2 backups) |
| `logs/bench.log` | Optimization bench playground only (`phase=bench-*`: upload, ingest, search, health) |

**Bench vs product:** Product library work appears in `logs/app.log` and optionally `logs/projects/<id>.log`. Bench playground (`:3001`) lines are tagged `phase=bench-upload`, `bench-ingest`, `bench-search`, etc., and are duplicated into `logs/bench.log` for isolated triage.

Quick filters (PowerShell):

```powershell
Select-String logs/bench.log -Pattern "bench-upload|BENCH upload"
Select-String logs/app.log -Pattern "phase=bench"
```

Live logs in the UI **LogPanel** include optional `project_id` and `phase` on each line; filter by knowledge base when multiple projects are active.

Startup (`python app.py`) streams API stdout during model load. If health does not pass within 120s, check `logs/app.log` for embedding/reranker errors.

### Corrupted product index (Chroma HNSW)

If ingest logs show `Error creating hnsw segment reader: Nothing found on disk` under `projects/<id>/vector_db`, the on-disk index is inconsistent (often after a failed ingest).

1. Stop the API (or use **Libraries → Operate → Clean index** in product UI).
2. Optionally delete `projects/<project_id>/vector_db` while the API is stopped.
3. Re-upload documents and run **Index** (ensure Excel duplicate-column fix is deployed).

Do **not** use the bench playground to recover production libraries; bench uses `vector_db/_bench` only (repo root, not `src/vector_db/_bench`). If the Playground file list is empty after a successful ingest, restart the API and confirm indexed files appear under **Staged and indexed files**; re-upload and ingest if an older build wrote only to the wrong folder.
