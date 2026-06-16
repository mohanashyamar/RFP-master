# Deploy checklist

End-to-end flow for rebuilding Docker images with recent application changes and verifying Postgres schema (including org prompt config migrations 027/028).

## Prerequisites

- Docker Desktop (or Docker Engine) running
- Python 3.11+ on the host
- `.env` synced: `python scripts/sync_env.py --profile prod --create --merge-missing`

## 1. Build prod images

**Windows:**

```powershell
.\scripts\docker\build-all.ps1 -Up
```

**Linux / macOS / CI:**

```bash
bash scripts/docker/build-all.sh --dual-tag-api --up
# or: make build-all UP=1
```

`-Up` / `--up` rebuilds images **and** force-recreates `api`, `mcp-gateway`, `ingest-worker`, `bge`, and `ui` using prod compose overlays (no dev bind mounts).

Without `-Up`, images are built only. Recreate containers manually or use `make dev` for hot-reload development.

## 2. What each image carries

| Image | Dockerfile | Key paths baked in |
|-------|------------|-------------------|
| `smartd-api-cpu` | `docker/api/Dockerfile` | `src/`, `api/`, `services/` (MCP gateway), `alembic/`, `config/`, `templates/` |
| `smartd-bge` | `docker/model-server/bge/Dockerfile` | `app.py`, `common.py`, `catalog_download.py` |
| `smartd-ui` | `docker/ui/Dockerfile` | Full `ui/` static build (org AI behavior panels, tenant admin) |
| `smartd-jina` | `docker/model-server/jina/Dockerfile` | Optional; profile `model-jina` |

`mcp-gateway` and `ingest-worker` reuse the API image with different commands.

Runtime data **not** in images (volume-mounted): `projects/`, `knowledge_base/`, model weights under `models/local/` and `smartd-models`.

## 3. Migrations

When `PROJECT_STORE=postgres` (RaaS overlay), the API runs Alembic on startup (`src/local_rag/adapters/fastapi/factory.py`). Recreating the `api` container applies migrations through head (including `027` / `028` for org prompt config).

Manual fallback (host Python, Postgres on localhost):

```bash
python scripts/ops/run_local_migrations.py
```

## 4. Verify

**Automated checklist** (Postgres + optional k8s):

```powershell
.\scripts\ops\run-deploy-checklist.ps1
```

**Health:**

```bash
curl -fsS http://localhost:8000/api/health/live
curl -fsS http://localhost:8081/health
```

**Prompt config tables:**

```bash
docker compose --env-file versions.env --env-file .env \
  -f docker-compose.yml -f docker-compose.raas.yml -f docker-compose.migrate.yml \
  --profile pgvector exec -T postgres psql -U smartd -d smartd -c \
  "SELECT tablename FROM pg_tables WHERE tablename LIKE 'org_%prompt%';"
```

**UI:** open the tenant Organization page and confirm the AI behavior / prompt configuration panels load.

## 5. Kubernetes / Jenkins

- Build and push per component: `Jenkinsfile.groovy` parameters `api`, `ui`, `bge`, `jina`
- Apply manifests: `make k8s-apply` or `make ops-deploy-checklist`
- MCP and ingest-worker deployments use the same API image with alternate commands (`k8s/mcp-gateway-deployment.yaml`, `k8s/ingest-worker-deployment.yaml`)

## 6. Regression tests

```bash
pytest tests/test_docker_build_scripts.py tests/test_jenkins_container_alignment.py -q
```
