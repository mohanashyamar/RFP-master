# Docker deployment

## Topology

```text
Browser → ui:8080 (nginx)
            ├─ /api/  → api:8000 (FastAPI)
            └─ /mcp/  → mcp-gateway:8081 (streamable HTTP MCP, optional proxy)

Agents (Cursor, etc.) → host:8081/mcp or ingress /mcp
```

Services in [`docker-compose.yml`](../docker-compose.yml):

| Service | Port | Role |
|---------|------|------|
| `api` | 8000 (internal) | REST API, ingest, org query |
| `mcp-gateway` | 8081 | Multi-tenant MCP (`search_org_knowledge(org_id, ...)`) |
| `ui` | 8080 | RAG Studio |

Shared volume `smartd-projects` holds `projects/_workspace` and org vector stores.

## Quick start

```bash
cp .env.docker.example .env
# Edit SMARTD_API_KEY and model paths
docker compose up --build
```

- UI: http://localhost:8080  
- API health: internal `http://api:8000/api/health`  
- MCP: http://localhost:8081/mcp (set `X-API-Key` header when `SMARTD_API_KEY` is set)

### Handoff (Windows)

For someone who only needs to run and try the app (no codebase setup):

**Prerequisites:** Docker Desktop (running), ~16 GB system RAM (colocated default), internet on first run (model download).

```powershell
.\run-docker-dev.ps1
```

The script creates `.env` from [`.env.docker.dev.example`](../.env.docker.dev.example) when missing, downloads models into `models/local/`, starts the colocated stack, waits for health, and opens http://localhost:8080.

| Flag | Purpose |
|------|---------|
| `-Split` | Separate `api` + `mcp-gateway` containers (~24 GB RAM) |
| `-NoBrowser` | Do not open the UI automatically |
| `-Stop` | Stop containers |
| `-Clean` | Stop and remove named volumes (prompts for confirmation) |

Stop without the script: `docker compose -f docker-compose.yml -f docker-compose.colocated.yml down`

## Environment (MCP)

| Variable | Default | Notes |
|----------|---------|--------|
| `MCP_TRANSPORT` | `streamable-http` | Only supported value |
| `MCP_PORT` | `8081` | Gateway listen port |
| `MCP_HOST_PORT` | `8081` | Host publish mapping |
| `SMARTD_API_KEY` | — | Required in production for API + MCP |
| `LOCAL_RAG_MANAGER_CACHE_MAX` | `8` | LRU org vector managers |

Stdio MCP is not supported in containers.

## Cursor config

Prefer **one MCP server per organization** (human-readable names in Cursor):

- RAG Studio → Organizations → **Copy Cursor MCP (all orgs)**, or `GET /api/mcp/cursor-config` on the API.
- Each entry uses the same URL with headers `X-API-Key` (if set) and `X-Org-Id: <org_id>`.

Minimal single-org example:

```json
{
  "mcpServers": {
    "SmartD — My Org": {
      "url": "http://localhost:8081/mcp",
      "headers": {
        "X-API-Key": "your-secret",
        "X-Org-Id": "my-org-id"
      }
    }
  }
}
```

You may still pass `org_id` on each tool call; it overrides `X-Org-Id`.

## Smoke check

After `docker compose up -d`:

```bash
bash scripts/docker/compose-smoke.sh
# Windows: .\scripts\docker\compose-smoke.ps1
```

Manual:

```bash
docker compose exec api curl -fsS http://127.0.0.1:8000/api/health
curl -fsS http://localhost:8081/health
```

CI runs MCP unit tests on every push; full compose smoke is available via **workflow_dispatch** on the `CI` workflow (requires local models on the runner or bind-mounted `./models/local`).

## Colocated profile (one container, ~half model RAM)

Runs API and MCP in a single container (one embedding/reranker load):

```bash
docker compose -f docker-compose.yml -f docker-compose.colocated.yml up --build
```

The `worker` service exposes ports **8000** and **8081** and uses network aliases `api` and `mcp-gateway` for the UI nginx config.

## Org-scoped API keys

Set `SMARTD_API_KEYS` (JSON) instead of a single admin `SMARTD_API_KEY` when tenants must not access each other's orgs:

```json
{"tenant-a-secret":["org-a"],"admin-secret":["*"]}
```

MCP and HTTP org routes return **403** when the key does not include the requested `org_id`.

## Troubleshooting

### UI shows “Cannot reach API” / `python app.py start`

In Docker this usually means the **API container failed startup**, not that you should run `python app.py start` on the host.

1. Check status: `docker compose ps` — `api` (or `worker`) should be **healthy**, not `starting` or restarting.
2. Read logs: `docker compose logs api --tail 100`
3. Open the UI at **http://localhost:8080** (not the Vite dev port 3000).

**Windows + repo on `D:\`:** Docker Desktop bind-mounts the drive **read-only** inside Linux containers. Model weights under `./models/local` are read-only by design; `registry.json` is stored in the writable volume `smartd-model-registry` (`LOCAL_MODELS_REGISTRY_DIR=/app/.cache/model-registry`). Rebuild after pulling this fix:

```powershell
docker compose down
docker compose up --build
```

Recommended handoff script (downloads models, colocated stack, health wait):

```powershell
.\run-docker-dev.ps1
```

**First boot is slow:** embedding/reranker load can take several minutes; API health may stay `starting` until models finish loading.

## Production notes

- Tune ingress timeouts for streamable HTTP (`proxy_buffering off`, long `proxy_read_timeout`).
- MCP and API each load embedding/reranker models once (plan for ~2× model RAM or use a colocated profile later).
- Org data on disk survives pod restart; in-memory warm state is rebuilt on first query.
