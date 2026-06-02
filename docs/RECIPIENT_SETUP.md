# Recipient setup (Git ZIP, no registry)

Use this when you received the project as a **zip archive** (not Docker Hub images).

## Prerequisites

1. **Docker Desktop** — installed and running.
2. **Python 3.11+** — on PATH as `python` (Windows) or `python3` (macOS/Linux).
3. **Resources** — ~16–24 GB RAM recommended; first run often takes **20–45 minutes** (image build + model download).

## One command

From the **repository root** (folder containing `docker-compose.yml`):

**Windows (PowerShell):**

```powershell
.\setup.ps1
```

**macOS / Linux / Git Bash:**

```bash
bash setup.sh
```

The script will:

1. Install `python-dotenv` (only host dependency).
2. Create `.env` from committed defaults (`POSTGRES_PASSWORD=changeme`, etc.).
3. Write `.env.local` with resolved ports.
4. Build Docker images locally (`api`, `mcp-gateway`, `ingest-worker`, `model-server-bge`).
5. Start the dev stack and open the UI in your browser.

Default UI: **http://localhost:8080** (or the URL printed at the end).

## Optional flags

| Flag | Effect |
|------|--------|
| `-NoBrowser` / `--no-browser` | Do not open the browser |
| `-IncludeJina` / `--include-jina` | Also build/start Jina model server (larger, slower) |
| `-SkipBuild` / `--skip-build` | Skip image build (faster re-run if images exist) |
| `-Stop` / `--stop` | Stop containers |
| `-Clean` / `--clean` | Stop and remove compose volumes (with confirmation) |

## After setup

- **Stop:** `.\setup.ps1 -Stop` or `bash setup.sh --stop`
- **Dev workflow (same stack):** `.\run-docker-dev.ps1`
- **Reset Chroma data:** `.\scripts\chroma-reset.ps1`

LLM API keys are only needed if you use generation features; the stack starts with local defaults.

## If you are packaging the zip (sender)

Exclude to keep the archive small and safe:

- `.env`, `.env.local` (secrets)
- `.data/` (Hugging Face caches)
- `logs/`, `.venv/`, `node_modules/`, `ui/node_modules/`
- `projects/` (unless you intend to ship demo data)

Include `setup.ps1`, `setup.sh`, and the full source tree.

See also: [DOCKER.md](DOCKER.md), [ENV_FILES.md](ENV_FILES.md).
