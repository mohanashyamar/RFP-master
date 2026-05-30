# Local development

## Python interpreter

Use **`python app.py`** from the repo root (you do not need `.\.venv\Scripts\python.exe` on Windows).

On startup, the launcher **re-executes into `.venv`** when that virtualenv exists, so the parent process and API/MCP children share one interpreter.

| Situation | Behavior |
|-----------|----------|
| `.venv` exists, PATH `python` is global | Re-exec into `.venv\Scripts\python.exe` (or `venv/bin/python`) |
| No `.venv` yet | Run **`python app.py setup`** first (creates venv from your current `python`) |
| Already using venv Python | No re-exec (same binary) |

Set `LOCAL_RAG_SKIP_VENV_REEXEC=1` only when debugging the bootstrap itself.

## Recommended: `app.py dev`

Starts:

- **API** with uvicorn `--reload` (port 8000)
- **MCP gateway** streamable HTTP (port 8081)
- **RAG Studio** Vite HMR (port 3000)
- **Bench UI** (port 3001) unless disabled

```bash
python app.py setup   # first time only
python app.py dev
```

The startup banner shows **Using Python:** with the resolved venv path and version.

### Cursor MCP (per organization)

1. Run `python app.py dev` (gateway on `http://127.0.0.1:8081/mcp`).
2. Dashboard → **Organizations** → **Copy Cursor MCP (all orgs)**.
3. Merge the JSON into `%USERPROFILE%\.cursor\mcp.json` (keep other servers such as SonarQube).
4. Reload Cursor MCP — you should see one row per organization (e.g. `SmartD — Acme Corp`).

Each entry sends `X-Org-Id` so tools may omit `org_id`; explicit `org_id` on a tool call still wins.

Single-org dev: use **Connection details** on one org for its snippet, or the minimal [`.mcp.json`](.mcp.json) entry `smartd-org-kb` and pass `org_id` on every call.

### Claude Desktop MCP (per organization)

Claude Desktop **does not** accept Cursor-style `url` + `headers` in `claude_desktop_config.json` — those entries are skipped at startup. Use the **Claude Desktop** JSON from **Connection details** (stdio bridge via `npx mcp-remote`).

1. Run `python app.py dev` (gateway on port 8081).
2. Dashboard → organization → **Connection details** → **Copy Claude JSON**.
3. Merge into `claude_desktop_config.json` under `mcpServers` (keep existing `preferences`).
4. Fully quit and restart Claude Desktop.

Config file locations:

| Install | Path |
|---------|------|
| Microsoft Store (Windows) | `%LOCALAPPDATA%\Packages\Claude_*\LocalCache\Roaming\Claude\claude_desktop_config.json` |
| Standard (Windows) | `%APPDATA%\Claude\claude_desktop_config.json` |
| macOS | `~/Library/Application Support/Claude/claude_desktop_config.json` |

Do **not** add `http://127.0.0.1:8081/mcp` via Settings → Connectors — remote connectors are reached from Anthropic’s cloud and cannot reach your machine. Local dev uses the JSON file + `mcp-remote` only.

Requires **Node/npx** on PATH for Claude Desktop. If the server fails to start, pin `mcp-remote@0.1.17` (already in generated snippets) or use the full path to `npx` in the `command` field.

### Flags

| Flag | Effect |
|------|--------|
| `--no-mcp` | API + UI only |
| `--no-ui` | API + MCP only |
| `--api-port` / `--mcp-port` | Change ports |

## `app.py start`

Production-like run **without** MCP by default. Use `--with-mcp` to also start the HTTP gateway on 8081.

`dev` and `start` use the **same** project venv for API/MCP; `dev` adds `--reload` and starts MCP by default.

## What reloads

| Component | Hot reload |
|-----------|------------|
| API Python | Yes (`--reload`) |
| MCP gateway Python | Restart gateway process on code change (manual or re-run dev) |
| Vite UI | Yes (HMR) |
| Embedding / reranker weights | No — restart MCP/API after model config changes |

## Multi-org

No process restart when switching organizations: pass `org_id` on each MCP tool call or REST org route.

Stdio MCP (`mcp_server/server.py`) was removed; use the HTTP gateway only.

## Troubleshooting

### `ImportError: cannot import name 'Documents' from 'chromadb'`

The **project venv** has a broken or partial ChromaDB install (not a `dev` vs `start` difference).

1. Note the interpreter path in the error or banner.
2. Reinstall in that venv:

   ```powershell
   python app.py setup
   ```

   Or manually:

   ```powershell
   .venv\Scripts\python.exe -m pip install "chromadb>=1.5.8"
   ```

3. Restart with `python app.py dev`.

Do not fix global/site Python unless you intentionally run without a project venv.

### API dependency preflight failed

Before starting API/MCP, the launcher checks that the project Python can import `uvicorn` and `chromadb`. If this fails, run `python app.py setup` or reinstall dependencies in the venv shown in the message.

### UI proxy `ECONNREFUSED 127.0.0.1:8000`

The API never finished starting (often due to the import errors above). Fix Python dependencies first; Vite will connect once `/api/health` is up.

## RFP companion corpus (org `rfp`)

Ground-truth RFP answers often cite policy and process documents that must be **in the knowledge base** to retrieve accurately. After adding files under `projects/rfp/uploads/`, re-ingest the **rfp** org (dashboard ingest or API).

**Companion checklist** (add PDFs/DOCX when available, then re-ingest):

| Document | Purpose |
|----------|---------|
| Charter Offshore Operations RFP Response (section refs) | Offshore / operations citations |
| `QMS_Human Resource Process_v4.0` | HR / staffing process detail |
| `ISMS_Data Encryption Policy_v1.1` | Security / encryption policy detail |
| Excelacom CICD Process Overview | DevOps / CI-CD citations |
| `rfp-kb-negative-anchors.md` | Curated **No** answers and high-risk facts (short matrix rows) |

**Negative anchors:** Edit `projects/rfp/uploads/rfp-kb-negative-anchors.md` when the master template changes (Question/Answer rows). Re-ingest so BM25 and vector search pick up updates.

**CLI re-ingest (project `rfp`, org vector DB):**

```powershell
cd D:\Workspace\RFP-master
python -c "
from pathlib import Path
from local_rag.project.loader import apply_project, load_manifest
from local_rag.project.context import set_active_project_id
from local_rag.org.context import set_active_org_id
from local_rag.ingest.build_db import build_database
from local_rag.ingest.parse_files import SUPPORTED_EXTENSIONS

set_active_project_id('rfp')
apply_project(load_manifest('rfp'), sync_process_runtime=True)
set_active_org_id('rfp')
uploads = Path('projects/rfp/uploads')
files = [str(p) for p in uploads.rglob('*') if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS]
print('Ingesting', len(files), 'file(s)...')
r = build_database(files, clean_first=False)
print('added', r.added, 'deleted', r.deleted, 'errors', r.errors)
"
```
