# Docker deployment

Run the **product UI** and **REST API** in containers for on-prem or hosted (SaaS-path) deployment. The stack uses a single browser origin: nginx serves the UI and proxies `/api` to the API process.

MCP (Claude Desktop stdio) is **not** included in this compose file; run `mcp_server/server.py` on the host or add a separate service if you need it.

## Prerequisites

- Docker Engine 24+ and Docker Compose v2
- **8 GB RAM minimum** (12 GB+ recommended while embedding/rerank models load)
- Disk for Hugging Face models (~1–2 GB for default `bge-small` + `bge-reranker-base`)

## Quick start

```bash
cp .env.docker.example .env
# Edit .env — set RFP_API_KEY for any network-exposed host

docker compose up --build
```

Open **http://localhost:8080** (override with `SMARTD_HTTP_PORT` in `.env`).

First startup loads weights from **`./models/local` on the host** (bind-mounted read-only). Model load can still take a few minutes; no Hub download when those folders are already populated.

## Architecture

```text
Browser → ui:8080 (nginx)
            ├─ /        → static React build
            └─ /api/*   → api:8000 (FastAPI + local_rag)
```

| Service | Role | Port |
|---------|------|------|
| `ui` | Product UI + reverse proxy | Published `8080` (default) |
| `api` | Hybrid RAG API, ingest, builder | Internal `8000` |

| Storage | Host path | Container path | Purpose |
|---------|-----------|----------------|---------|
| Bind mount | `./models/local` | `/app/models/local` (ro) | Your downloaded Hugging Face weights |
| Named volume | — | `/app/projects` | Libraries, workspace, indexes |
| Named volume | — | `/app/vector_db` | Legacy/default Chroma path |
| Named volume | — | `/app/knowledge_base` | Staged corpus paths |
| Named volume | — | `/app/logs` | Application logs |

## Configuration

All variables in [`.env.docker.example`](../.env.docker.example) map to the same names used in [`.env.example`](../.env.example). Important production settings:

| Variable | Recommendation |
|----------|----------------|
| `RFP_API_KEY` | **Set** for any host reachable beyond localhost. Injected by nginx, not exposed to the browser. |
| `CORS_ALLOWED_ORIGINS` | Match the UI URL (e.g. `https://smartd.example.com`) |
| `LOCAL_RAG_DEV_MODE` | `0` (disables `/docs`) |
| `SMARTD_AUTO_DOWNLOAD_MODELS` | `0` (default) — uses host `./models/local` |
| `HF_OFFLINE` | `true` (default) — no Hub access at runtime |
| `SMARTD_REQUIRE_LOCAL_MODELS` | `1` (default) — fail fast if weights are missing |

Expected folders under `models/local/` (match `EMBEDDING_MODEL` / `RERANKER_MODEL`):

- `BAAI/bge-small-en-v1.5/` (default embedding)
- `BAAI/bge-reranker-base/` (default reranker)

You also have `BAAI/bge-base-en-v1.5/` — set `EMBEDDING_MODEL=BAAI/bge-base-en-v1.5` in `.env` to use it.

### Download models on the host (if folder is empty)

```bash
mkdir -p models/local
docker compose run --rm api python -c "
from local_rag.models.downloader import download_model
download_model('BAAI/bge-small-en-v1.5')
download_model('BAAI/bge-reranker-base')
"
```

Or set `SMARTD_AUTO_DOWNLOAD_MODELS=1` and remove `HF_OFFLINE` for one online first boot (writable mount required — drop `:ro` on the models volume).

### Bind-mount other host paths

Example `docker-compose.override.yml`:

```yaml
services:
  api:
    volumes:
      - ./projects:/app/projects
```

## Health and scaling

- API liveness: `GET /api/health` (used by Compose `service_healthy`)
- Status / KB details: `GET /api/status` (no API key required)
- Run **one API replica** per GPU/CPU with loaded models; scale UI horizontally behind a load balancer only if sessions are stateless and all API instances share the same `projects` / index storage.

## SaaS readiness notes

This compose stack is **single-tenant**: one organization, one set of volumes. It is structured so a future hosted tier can:

- Replace named volumes with object storage / managed DB backends
- Put OAuth or tenant routing in front of nginx
- Run API on GPU nodes and UI on lightweight nodes

The kernel already uses env-driven paths (`VECTOR_DB_PATH`, `projects/`, `CORS_ALLOWED_ORIGINS`, `RFP_API_KEY`) — avoid hardcoding host paths in manifests when targeting containers.

Multi-tenancy, RBAC, and per-tenant billing are **post-MVP** (see [PRODUCT_VISION.md](PRODUCT_VISION.md)).

## Bench UI (optional)

The optimization bench is not part of the default image. For internal tuning, run locally with `python app.py` or build `npm run build:bench` and serve behind a separate host/port — do not point bench at production `projects/` indexes.

## Troubleshooting

| Symptom | Check |
|---------|--------|
| API container exits on start | `docker compose logs api` — missing models, OOM, or preload failure |
| UI 502 on `/api` | API not healthy yet; wait for model load or reduce `deploy.resources.limits` if too low |
| 401 on API calls | `RFP_API_KEY` mismatch between `.env` and ui proxy injection |
| CORS errors | `CORS_ALLOWED_ORIGINS` must include the exact browser origin (scheme + host + port) |

## Build images only

```bash
docker compose build
docker tag smartd-api:local your-registry/smartd-api:1.0.0
docker tag smartd-ui:local your-registry/smartd-ui:1.0.0
```

Push to your registry and deploy with the same compose file or your orchestrator (Kubernetes, ECS, etc.).
