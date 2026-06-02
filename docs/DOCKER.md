# Docker images and build workflow

Compose is the source of truth for image names and Dockerfiles. Use the scripts below for a full prod/share build; use `run-docker-dev.ps1` or `make dev` for local development with hot reload.

## Handoff via ZIP (no registry)

If you received the repo as a **zip archive**, the recipient should **not** use `build-all` first. Use the one-command setup:

| Role | Command |
|------|---------|
| Recipient | `.\setup.ps1` (Windows) or `bash setup.sh` |
| Publisher (optional prod images + Hub) | `.\scripts\docker\build-all.ps1 -Registry <namespace> -Push` |

`setup.ps1` builds images locally, creates `.env` from defaults, and starts the **dev** stack (Vite UI). See [RECIPIENT_SETUP.md](RECIPIENT_SETUP.md).

## Custom images

| Image | Dockerfile | Used by |
|-------|------------|---------|
| `smartd-api-cpu:local` | `docker/api/Dockerfile` | `api`, `mcp-gateway`, `ingest-worker` (RaaS overlay) |
| `smartd-api:local` | Same as API | Legacy alias; K8s samples may use either after `build-all -DualTagApi` |
| `smartd-ui:local` | `docker/ui/Dockerfile` | `ui` in prod compose (nginx + static assets) |
| `smartd-model-server-bge:local` | `docker/model-server/bge/Dockerfile` | `model-server-bge` |
| `smartd-model-server-jina:local` | `docker/model-server/jina/Dockerfile` | `model-server-jina` (optional, Compose profile) |

## Pulled images (not built here)

| Image | Service |
|-------|---------|
| `chromadb/chroma:latest` | `chroma` |
| `redis:7-alpine` | `redis` |
| `postgres:16-alpine` | `postgres` |
| `grafana/*`, `prom/prometheus` | observability overlay |

## Compose stacks

| Goal | Files |
|------|--------|
| Prod-like RaaS | `docker-compose.yml` + `docker-compose.raas.yml` |
| Local dev (hot reload) | above + `docker-compose.dev.yml` |
| GPU on model servers | above + `docker-compose.gpu.yml` |
| Optional Jina model server | add `--profile model-jina` |
| Observability | add `docker-compose.observability.yml` |

## Build all images (prod / share)

Windows (repo root):

```powershell
.\scripts\docker\build-all.ps1
```

Linux / macOS / Git Bash:

```bash
bash scripts/docker/build-all.sh
```

Options:

- `-IncludeJina` / `--include-jina` — also build `model-server-jina` (large).
- `-SkipUi` / `--skip-ui` — skip `smartd-ui` (dev uses Vite via `docker-compose.dev.yml`).
- `-DualTagApi` / `--dual-tag-api` — tag `smartd-api-cpu:local` as `smartd-api:local` for K8s manifests.
- `-Registry <namespace>` / `--registry <namespace>` — tag (and push if `DOCKERHUB_TOKEN` or `docker login` is set) e.g. `myuser/smartd-api-cpu:local`.

Env sync runs by default (`scripts/sync_env.py --profile prod --create --merge-missing`). Pass `-SkipSyncEnv` to skip.

## Local development

```powershell
.\run-docker-dev.ps1
```

- Merges dev env, starts RaaS + dev overlay.
- UI runs as **Vite** on `node:20-alpine` (not `smartd-ui:local`).
- `-Build` rebuilds API, MCP, ingest worker, and BGE images, then starts with `compose up --build` (not UI/Jina unless you use `build-all`).

```bash
make dev          # same stack with GNU make
make prod         # baked images, no dev bind-mounts
make build        # RaaS build all non-profile services
```

## Volumes and caches

| Path / volume | Purpose |
|---------------|---------|
| `.data/model-server-bge-hf/` | Hugging Face cache for BGE (survives container recreate) |
| `.data/model-server-jina-hf/` | HF cache for Jina |
| `smartd-chroma-data` | Chroma persistence |
| `smartd-postgres-data` | Postgres data |
| `projects/`, `logs/` | Dev bind-mounts (`docker-compose.dev.yml`) |

Reset Chroma volume: `.\scripts\chroma-reset.ps1`

## Private registry (Docker Hub)

1. Set each repository to **Private** in Docker Hub.
2. Add collaborators with read access.
3. Build and push:

```powershell
$env:DOCKERHUB_TOKEN = "<access-token>"   # optional; or use docker login
.\scripts\docker\build-all.ps1 -Registry mohanashyam1902
```

Recipient:

```powershell
docker login
docker pull mohanashyam1902/smartd-api-cpu:local
docker pull mohanashyam1902/smartd-ui:local
docker pull mohanashyam1902/smartd-model-server-bge:local
# optional:
docker pull mohanashyam1902/smartd-model-server-jina:local
```

## Kubernetes

Sample manifests under `k8s/` expect **`smartd-api-cpu:local`** for API and ingest worker (same image, different commands). Build locally or pull from your registry, then load into the cluster image cache or reference the registry path.

See also: [ENV_FILES.md](ENV_FILES.md) for `.env` / `sync_env.py`.
