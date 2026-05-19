# RAG Studio

Enterprise wizard for building knowledge bases without framework jargon. Powered by `local_rag` (internal teams only).

## Audiences

| Audience | Surface |
|----------|---------|
| End users / operators | **RAG Studio** product UI (`index.html`, port 3000) — wizard, Search Stacks, plain language |
| Backend / framework team | **Optimization bench** (`bench.html`, port 3001) — Settings, Search, Benchmark for tuning; not shipped to end users |
| Framework team (code) | `src/local_rag/`, `models/catalog.json`, `models/search_stacks.json` |

Dev launcher: `python app.py` starts API, RAG Studio (port 3000), bench UI (port 3001), and MCP together.  
Trim with `python app.py --no-mcp` or `--no-bench-ui` when preparing production-like runs.

## Search Stacks (enterprise)

| Stack id | User label | Embedding (internal) |
|----------|------------|----------------------|
| `standard` | Standard | BGE small |
| `balanced` | Balanced — recommended (default) | BGE small |
| `high` | High quality | BGE base |

Stacks expand server-side; users never pick embedding and reranker independently.

## Project layout

```
projects/<project_id>/
  kb.project.yaml    # manifest (JSON on disk in MVP)
  .env               # generated bench keys
  data/              # upload staging
  vector_db/         # Chroma + BM25
```

## API

- `GET /api/projects/stacks` — stack cards for UI
- `GET /api/projects` — list projects
- `POST /api/projects` — create
- `PATCH /api/projects/{id}` — update
- `POST /api/projects/{id}/stack` — set Search Stack
- `GET /api/projects/{id}/compatibility` — internal issues + user status
- `POST /api/projects/{id}/apply` — write manifest + activate bench `.env`
- `POST /api/projects/{id}/test-search` — test query
- `POST /api/projects/{id}/export` — scaffold `apps/<name>/`
- `GET /api/environment/capabilities` — soft RAM warnings only (never blocks)

## Compatibility

All validation runs in `local_rag.compatibility.validate_project()`. UI maps codes via `ui/src/studio/messages.js`.

## End-to-end flow (enterprise)

1. **RAG Studio** → name KB → apply database paths  
2. **Files** → upload → **Index now** (project-scoped staging)  
3. **Quality** → pick Search Stack → apply  
4. **Try & connect** → test search → copy MCP snippet  

Status strip: Files → Indexed → Search ready (fingerprint updates after ingest).

## See also

- [FRAMEWORK.md](FRAMEWORK.md) — kernel API
- [ADOPTION.md](ADOPTION.md) — `local-rag init` for internal teams
- [RAG_STUDIO_IT.md](RAG_STUDIO_IT.md) — deployment profiles for IT
