# Configuration layering

How settings flow through the RFP / RAG Studio stack. Use this when deciding where a new knob belongs.

## Layers (bottom to top)

| Layer | Source | Who edits | Purpose |
|-------|--------|-----------|---------|
| 1. Code defaults | [`settings_schema.py`](../src/local_rag/settings_schema.py) `BUILTIN_DEFAULTS` | Framework | Safe baselines |
| 2. Curated catalogs | [`models/search_stacks.json`](../models/search_stacks.json), model catalog | Framework | Search Stacks, model compatibility |
| 3. Workspace manifest | `projects/_workspace/workspace.yaml` | RAG Studio Structure step | Org tree, storage profile, collection bindings |
| 4. Project manifest | `projects/<id>/kb.project.yaml` | RAG Studio / operator | Per–collection library truth |
| 5. Deployment profile | `config/profiles/*.yaml` (optional) | IT | Host-wide overlay via `CONFIG_PROFILE` |
| 6. Environment | Root `.env`, `projects/<id>/.env` | IT / bench | Secrets, infra, expert overrides |

Later layers override earlier ones for the same key.

## Who uses what

| Surface | Edits | Must not |
|---------|-------|----------|
| **RAG Studio** (product UI) | Manifest fields, Search Stack id, corpus tags, ingest enrich/PDF mode | Raw env keys, dimensions, fingerprint, parent-child internals |
| **Optimization bench** | `PUT /api/config` (allowed keys) | Shipped to end users in production |
| **IT / DevOps** | Root `.env` secrets, `CONFIG_PROFILE`, paths | Per-KB tuning in shared root `.env |

## Change classes

Encoded in [`api/routes/config.py`](../api/routes/config.py) and bench UI copy:

| Class | Examples | Effect |
|-------|----------|--------|
| **Cold** | `EMBEDDING_MODEL`, `CLOUD_INFERENCE_ENABLED`, `COLLECTION_NAME` | Restart API (and MCP if used) |
| **Hot** | `RETRIEVAL_CONFIDENCE_THRESHOLD`, `RRF_K`, `QUERY_VARIANT_MODE` | Applied live via `reload_runtime_config()` |
| **Ingest only** | `INGEST_CHUNK_SIZE_TOKENS`, Excel modes | Next ingest job only |

## Runtime API (kernel)

- **`get_runtime_config()`** — merged string map for all allowed keys ([`local_rag.runtime_config.resolver`](../src/local_rag/runtime_config/resolver.py)).
- **`reload_runtime_config()`** — re-merge layers and refresh `local_rag.config` module globals (replaces `importlib.reload(config)` for hot tuning).
- **`set_active_manifest()`** — after RAG Studio apply; manifest slice merged into runtime without requiring every key in root `.env`.

## What belongs in root `.env`

**Keep (deployment / secrets):**

- API keys (`TIR_*`, `GEMINI_*`, `JINA_*`, `LLM_*`)
- `HF_OFFLINE`, optional `HF_HOME`
- `MCP_REQUIRE_LOCAL_INFERENCE`, `MCP_LOG_REDACT`
- `CORS_ALLOWED_ORIGINS` — comma-separated browser origins (default `http://localhost:3000,http://localhost:3001`; no wildcard in production)
- `MAX_UPLOAD_BYTES` — per-file cap for `POST /api/ingest/upload` (default 100 MB)
- `LOCAL_RAG_DEV_MODE` — when `1`/`true`/`yes`, exposes `/docs` and `/redoc` and allows dev-only BM25 key fallback
- `RFP_DB_ENCRYPTION_KEY` (also encrypts Builder API keys in `projects/_workspace/credentials.json`; optional alias `SMARTD_CREDENTIAL_KEY`)
- `SMARTD_AUTO_DOWNLOAD_MODELS` — when `1`/`true`, `RAGApp.startup()` downloads missing HuggingFace models into `models/local/`
- Optional `CONFIG_PROFILE=workstation` or `search-server`

**Avoid for enterprise operators (use manifest + stack instead):**

- Retrieval tuning (`RETRIEVAL_*`, `RRF_*`, `VECTOR_FETCH_*`, `CROSS_ENCODER_*`)
- Per-KB paths (`VECTOR_DB_PATH`, `COLLECTION_NAME`) — these come from manifest on apply

Bench developers may still set tuning keys in `.env` for experiments; RAG Studio apply does not need to copy them to root `.env`.

## Active project pointer (multi-process sync)

RAG Studio **Apply** writes `projects/.active_project` (project id) and loads the manifest in that API process. **MCP and a new API process** read the same file on startup via `apply_active_project_to_runtime()` so Claude does not stay on root `vector_db/` (legacy bench) by mistake.

If Claude shows the wrong chunk count, confirm `projects/.active_project` matches your KB, then **restart Claude Desktop** (MCP loads models once at spawn).

## Per-project files

```
projects/<project_id>/
  kb.project.yaml    # source of truth (behavior)
  .env               # generated on apply (subprocess compatibility)
  vector_db/
  data/
  uploads/
```

## Production deployment

See [RAG_STUDIO_IT.md](RAG_STUDIO_IT.md) and profile files under [`config/profiles/`](../config/profiles/).

- Ship **product UI build** only; bench UI optional on internal port.
- One API process per stack profile; do not run API + MCP with full models on the same small host unless IT accepts 2× RAM.

### Secrets (never in git)

| Secret keys | Store in |
|-------------|----------|
| `TIR_API_KEY`, `GEMINI_API_KEY`, `JINA_API_KEY`, `LLM_API_KEY` | Vault / K8s Secret / host env |
| `RFP_DB_ENCRYPTION_KEY` | Same; rotate with re-ingest plan |

`GET /api/config` returns allowed keys for the bench UI; mask keys containing `KEY`, `TOKEN`, or `SECRET` in logs. Do not expose secrets in product RAG Studio responses.

### Deployment profiles

Set `CONFIG_PROFILE=workstation` or `search-server` in root `.env`. Profiles load from [`config/profiles/`](../config/profiles/) and apply **before** env overrides, **after** code defaults.

Optional per-project secrets file (future): `projects/<id>/.env.secrets` for IT-only keys scoped to one KB.

## Retrieval tuning calibration

Use `eval/golden_queries.jsonl` and:

```bash
python benchmark_retrieval.py --eval-only --top-n 5
```

Adjust `retrieval.profile` in `kb.project.yaml` (strict / balanced / permissive) rather than many env floats. Document threshold sweeps in your ops runbook when changing reranker models.

## Query variant modes

| Mode | Use |
|------|-----|
| `smart` | Default — heuristics + RFP synonyms + optional templates on compliance triggers |
| `full` | Original query + all RFP templates |
| `hyde` | Adds one LLM hypothetical passage (requires `LLM_PROVIDER` configured) |

Set via manifest `retrieval.variant_mode` (RAG Studio), not new public env keys for operators.

## Adding new retrieval features (e.g. MMR, parent–child)

Add fields under `manifest.retrieval` and kernel logic in `local_rag` — **not** new public `.env` keys for RAG Studio.

## Ingest-only (Zone 1)

| Key | Default | Purpose |
|-----|---------|---------|
| `INGEST_CORPUS_TAGS` | (empty) | JSON object merged into every chunk, e.g. `{"team":"infosec","doc_year":"2024"}` |
| `INGEST_ENRICH_METADATA` | `false` | When `true`, one LLM call per file adds `team`, `doc_year`, `corpus_type`, `business_unit` to chunk metadata (requires `LLM_PROVIDER` / `LLM_MODEL`) |
| `INGEST_PDF_TABLE_MODE` | `auto` | `auto` uses pdfplumber for PDF tables; `markitdown_only` skips table extraction |

Search filters (`filter_team`, `filter_doc_year`, etc.) match these metadata keys.

### Workspace vs project manifest

- **Workspace** (`projects/_workspace/workspace.yaml`) — organization name, `storage_profile`, structure nodes (division / team / collection). Each collection leaf references a `project_id`.
- **Project** (`projects/<project_id>/kb.project.yaml`) — stack, ingest, index paths, fingerprint for that library only.

See [WORKSPACE_STRUCTURE.md](WORKSPACE_STRUCTURE.md) and [RAG_BUILDER.md](RAG_BUILDER.md).

### RAG Studio (product UI)

Consumer wizard maps manifest slices only (applied via **Save & apply** before ingest):

| Manifest path | Studio step | Effect |
|---------------|-------------|--------|
| `corpus.tags` | Files → Document labels | `INGEST_CORPUS_TAGS` on next index |
| `ingest.enrich_metadata` | Files → Enrich toggle | `INGEST_ENRICH_METADATA` (needs LLM in root `.env`) |
| `ingest.pdf_table_mode` | IT manifest / defaults | `INGEST_PDF_TABLE_MODE` |
| `chunking.tabular.mode` | Stack / manifest | `INGEST_EXCEL_MARKDOWN_MODE` |
| Search filters | Try & connect → Narrow search | `test-search` metadata filters |

Bench **Settings** exposes the same ingest keys as raw env for IT (`INGEST_CORPUS_TAGS`, etc.). Re-index after changing ingest-only keys.

**Folder sync (optional):** Files step → **Sync from server folder** calls `POST /api/projects/{id}/connector/folder` when `CONNECTOR_ALLOWED_ROOTS` lists permitted paths (OS path separator).

### Local folder connector (CLI)

```bash
local-rag connector folder --source ./incoming --staging ./projects/my-kb/uploads
```

Copies supported files into a flat staging folder, then runs the same ingest pipeline as API upload (`IngestPipeline` → incremental chunk diff).
