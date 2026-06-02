# Environment files

## Two files for Docker dev

| File | Who maintains it | Contents |
|------|------------------|----------|
| [`.env`](../.env) | **You** (secrets, profile). Updated by `scripts/sync_env.py` for missing keys only. | Postgres, Redis, and required Chroma server keys (`CHROMA_HOST`, `CHROMA_PORT`), dev/prod flags, optional LLM keys |
| [`.env.local`](../.env.local) | **Generated** — do not edit | Host ports, public URLs, `MODEL_SERVER_*_URL`, default embed/rerank from `models/*.json` |

Canonical model routing: [`models/catalog.json`](../models/catalog.json), [`models/servers.json`](../models/servers.json), [`models/search_stacks.json`](../models/search_stacks.json).

## Setup (after clone or pull)

```bash
python scripts/sync_env.py --profile dev --create --merge-missing
python scripts/dev_stack_preflight.py --for-compose-up
make dev
```

Or on Windows: `.\run-docker-dev.ps1` (runs sync + preflight).

## Live reload in Docker dev (`docker-compose.dev.yml`)

| What you edit | How it applies |
|---------------|----------------|
| `src/`, `api/`, `apps/`, `services/` | `watchfiles` restarts API, ingest-worker, MCP |
| `config/`, `templates/`, `models/*.json` | Same (default filter — restarts on JSON/YAML too) |
| `.env` / `.env.local` (mounted in container) | Process restart when file changes |
| `projects/`, `knowledge_base/`, `logs/` | **Host bind-mount** — visible immediately; manifests do not auto-restart (avoids ingest churn) |
| `ui/` | Vite HMR |
| `docker/model-server/app.py`, `models/` | uvicorn `--reload` on model-server |

Re-run **`.\run-docker-dev.ps1 -Recreate`** once after pulling dev-compose changes so containers use host `projects/` instead of the old named volume.

Still requires **image rebuild** or **`-Recreate`**: `requirements*.lock`, Dockerfile, entrypoint. Use **`-Fresh`** only when you want `compose down` before start (default start leaves running containers up).

`make dev` does not tear down the stack between runs.

`sync_env` reads [`env/compose.defaults.env`](../env/compose.defaults.env) (and [`env/compose.prod.defaults.env`](../env/compose.prod.defaults.env) for `--profile prod`). It **never overwrites** keys already in your `.env`.

## Postgres: when the app uses it

Postgres is used only when **both** are set:

- `PROJECT_STORE=postgres`
- `DATABASE_URL` (non-empty)

| Feature | Needs Postgres |
|---------|----------------|
| Ingest queue | No — uses Redis + Chroma |
| Vectors / retrieval | No |
| Projects on disk (`PROJECT_STORE=yaml`, default) | No |
| DB-backed workspace/projects, admin API keys | Yes |

Compose still needs `POSTGRES_*` and `DATABASE_URL` in `.env` so the `postgres` service in `docker-compose.raas.yml` interpolates correctly, even when the app uses `PROJECT_STORE=yaml`.

Default dev: `PROJECT_STORE=yaml`. Set `PROJECT_STORE=postgres` only when you want DB-backed manifests and Postgres API keys (run Alembic / migrations as needed).

## Production Docker

```bash
python scripts/sync_env.py --profile prod --merge-missing
# Set SMARTD_API_KEY and POSTGRES_PASSWORD in .env before shared deploy
make prod
```

## Split-host / remote ingest worker

On the **worker host**, maintain that machine’s `.env` (not `.env.local` from your laptop). Required keys:

- `SMARTD_DEPLOY_PROFILE=split-remote`
- `CHROMA_HOST`, `CHROMA_PORT` — required; hostname reachable from the worker
- `REDIS_URL` — queue broker
- `DATABASE_URL` — only if `PROJECT_STORE=postgres`
- Model server URLs from `models/servers.json` `url_env` keys (reachable from worker)

Validate: `python scripts/validate_backend_urls.py`

Local `vector_db` fallback mode is deprecated/unsupported. Chroma server is the only vector source of truth.

## Other env files (not the Docker stack)

| File | Purpose |
|------|---------|
| `.env.sonar` | Local SonarQube (from `.env.sonar.example`) |
| `templates/app/.env.example` | App export scaffolding |
| `apps/test/.env.example` | Test fixture |

## Compose interpolation

`docker compose` resolves `${POSTGRES_USER}` etc. from the project `.env` and `--env-file` at CLI time. Service `env_file:` in YAML does **not** supply those substitutions. Use `make ps` / `make dev` so `.env` and `.env.local` are always passed.
