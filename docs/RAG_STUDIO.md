# RAG Studio (product UI)

The **shipped operator UI** for SmartD ([PRODUCT_VISION.md](PRODUCT_VISION.md)). User-facing title: **RAG Studio** (`ui/src/studio/copy.js`). The retrieval kernel (`local_rag`) is internal-only.

## UI surfaces

| Audience | Surface | URL (dev) | Role |
|----------|---------|-----------|------|
| Operators | **Product UI (RAG Studio)** | `http://127.0.0.1:3000` | Platform builder + Libraries (Operate / Pipeline) |
| Developers / IT | **Optimization bench** | `http://127.0.0.1:3001/bench.html` | Isolated playground — never touches production library indexes |

Dev launcher: `python app.py` starts product UI, bench UI, API, and MCP.  
Production: ship `npm run build` (product); use `--no-bench-ui` / `--no-mcp` when trimming.

## Product UI (current entry: `ProductApp`)

Mounted from `ui/src/main.jsx` → `ui/src/product/ProductApp.jsx`.

| Tab | What operators do |
|-----|-------------------|
| **Platform builder** | Configure search database (Chroma), organization structure block, default indexing/reranking models, API credentials. **Save** / **Compile** writes `workspace.yaml` and library manifests. |
| **Libraries** | Pick a document library (workspace collection). **Operate** — upload, index, test search. **Pipeline** — per-library canvas (sources, chunking, search, generator, connect). |

Typical flow:

1. **Platform builder** — set defaults and compile organization structure.
2. **Libraries → Pipeline** — configure the library pipeline; **Save & compile**.
3. **Libraries → Operate** — **Apply** active project, upload files, **Index**, test search (`POST /api/projects/{id}/test-search` or ingest UI).
4. Optional: **Generator** block enables `POST /api/generate` for LLM answers; leave disabled for retrieval-only (ranked chunks, no synthesis).

See [RAG_BUILDER.md](RAG_BUILDER.md) for design files and `/api/builder` routes.

## Legacy wizard (`RagStudio.jsx`)

A six-step wizard (`Name → Structure → Database → Files → Quality → Try & connect`) still exists under `ui/src/pages/studio/RagStudio.jsx` but is **not** the product entry point. It uses **Search stacks** (`GET /api/projects/stacks`) on the Quality step. New work should target **Builder + Libraries** unless explicitly reviving the wizard.

## Bench flow (internal)

| Tab | API prefix | Storage |
|-----|------------|---------|
| Playground corpus | `/api/bench/ingest/*` | `vector_db/_bench/uploads` → `vector_db/_bench` |
| Model lab | `/api/bench/models/validate-combo` | Probe + fingerprint vs playground index |
| Search / generate | `/api/bench/search`, `/api/bench/generate` | `vector_db/_bench` |
| Benchmark | `/api/bench/search` | Same playground index |
| Settings | `/api/config` | Tuning keys (experiments only) |

Use bench to validate embedding + reranker pairs before adding them to `models/search_stacks.json` or the Builder model catalog.

## Search stacks (legacy parallel path)

Preset bundles in `models/search_stacks.json` — used by `/api/projects/stacks` and the unwired `RagStudio` wizard:

| Stack id | User label | Embedding |
|----------|------------|-----------|
| `standard` | Standard | BGE small |
| `balanced` | Balanced (default) | BGE small |
| `high` | High quality | BGE base |

**Builder path (preferred):** per-library embedding and rerank blocks in `library.design.yaml` compile into `kb.project.yaml` (see [RAG_BUILDER.md](RAG_BUILDER.md)).

## Project layout

```
projects/_workspace/
  platform.design.yaml
  workspace.yaml
  credentials.json
projects/<project_id>/
  library.design.yaml
  kb.project.yaml
  .env
  data/              # knowledge base path (ingest source)
  uploads/           # staging until index succeeds
  vector_db/         # Chroma + BM25 (product)
models/local/        # offline HuggingFace installs
vector_db/_bench/    # bench playground only
```

## API (product — main prefixes)

| Prefix | Purpose |
|--------|---------|
| `/api/builder` | Platform/library design, compile, credentials, templates |
| `/api/workspace` | Structure CRUD, scoped search |
| `/api/projects` | Project CRUD, apply, stacks (legacy), test-search |
| `/api/ingest` | Upload and index (active project) |
| `/api/search` | Hybrid search (active project) |
| `/api/generate` | Retrieval + optional LLM answer |
| `/api/models` | Download/list local HuggingFace models |
| `/api/prompt-templates` | Prompt template registry |
| `/api/health`, `/api/status` | Readiness |

OpenAPI: `http://127.0.0.1:8000/docs`

## API (bench)

- `GET /api/bench/health`, `GET /api/bench/status`
- `POST /api/bench/ingest/*`
- `POST /api/bench/search`, `POST /api/bench/generate`
- `POST /api/bench/models/validate-combo`

## See also

- [README.md](README.md)
- [PRODUCT_VISION.md](PRODUCT_VISION.md)
- [RAG_BUILDER.md](RAG_BUILDER.md)
- [RAG_STUDIO_IT.md](RAG_STUDIO_IT.md)
- [WORKSPACE_STRUCTURE.md](WORKSPACE_STRUCTURE.md)
- [FRAMEWORK.md](FRAMEWORK.md)
