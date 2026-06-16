# SonarQube Community Edition — Local Enterprise Workflow

This repo uses **SonarQube Community Edition (CE)** on the developer machine (`http://localhost:9005`, project key **`rfp-master`**). Quality enforcement is shift-left: IDE and MCP give live feedback; the scanner publishes authoritative metrics to the CE dashboard before merge.

## Prerequisites

| Requirement | Purpose |
|-------------|---------|
| JDK 17+ | Run SonarQube CE ZIP |
| Docker Desktop | SonarQube MCP bridge (`mcp/sonarqube`) |
| SonarLint extension (Cursor/VS Code) | Layer 1 — connected mode + IDE bridge |
| `sonar-scanner` CLI or `-UseDocker` | Layer 3 — full project scan |
| `.env.sonar` | Local secrets (gitignored) |

## One-time CE install

1. Download [SonarQube Community Build](https://www.sonarsource.com/products/sonarque/community/) ZIP.
2. Extract to a path **without spaces or parentheses** (e.g. `C:\sonarqube`). Use `scripts/sonar/rehome-install.ps1` if needed.
3. Copy `.env.sonar.example` → `.env.sonar` and set:
   - `SONAR_HOME=C:\sonarqube`
   - `SONAR_ADMIN_PASSWORD=` (matches first-login admin password)
4. Optional: set CE listen port to 9005 in `$SONAR_HOME/conf/sonar.properties` if not default.

## Team onboarding (five commands)

```powershell
# 1. Install SonarLint in Cursor; use "Setup MCP Server" quick action if offered.

# 2. One-shot enterprise setup (start CE, bootstrap, quality gate, MCP, SonarLint)
.\scripts\sonar\setup-enterprise.ps1

# 3. Restart MCP in Cursor → Settings → MCP → sonarqube → Restart

# 4. Reload Cursor window (Ctrl+Shift+P → Developer: Reload Window)

# 5. Verify
.\scripts\sonar\verify-connection.ps1
.\scripts\sonar\verify-mcp-bridge.ps1
```

## Three analysis layers

| Layer | When | Tool | Updates CE dashboard? |
|-------|------|------|------------------------|
| **1 — IDE** | Every save | SonarLint connected mode | No |
| **2 — MCP bridge** | Per file during agent fixes | `analyze_file_list`, `toggle_automatic_analysis` | No |
| **3 — Scanner** | End of batch / pre-PR | `scripts/sonar/run-scan.ps1` | Yes |

```
Developer edits → SonarLint (instant) → MCP analyze_file_list (per file) → sonar-scanner (dashboard)
```

Layer 2 requires the **IDE bridge**: `SONARQUBE_IDE_PORT` (default `64120`) in `%USERPROFILE%\.cursor\mcp.json`, set by `configure-cursor-mcp.ps1` or SonarLint’s MCP setup action.

See also: [`.cursor/SONAR_FIX_WORKFLOW.md`](../.cursor/SONAR_FIX_WORKFLOW.md) for agent fix loops.

## Configuration files

| File | Role |
|------|------|
| `.env.sonar` | Token, admin password, `SONAR_HOME`, optional `SONARQUBE_IDE_PORT` |
| `sonar-project.properties` | Scanner sources, exclusions, coverage paths |
| `.sonarlint/connectedMode.json` | Workspace project binding |
| `.vscode/settings.json` | SonarLint connection metadata (no token) |
| `%USERPROFILE%\.cursor\mcp.json` | Docker MCP bridge (token in env, not committed) |
| `.cursor/mcp.sonar.example.json` | Committed MCP template |

**Token hygiene:** use **user tokens** only. Never commit `.env.sonar` or tokens in `mcp.json` to git.

## Daily commands

```powershell
.\scripts\sonar\start-local.ps1          # start CE if stopped
.\scripts\sonar\run-scan.ps1             # full-stack: Python + UI coverage, scan, dashboard sync
.\scripts\sonar\run-scan.ps1 -SkipUi     # Python-only (faster)
.\scripts\sonar\export-open-issues.ps1   # JSON backlog for agents
```

`run-scan.ps1` calls `run-coverage.ps1` internally (UI lcov included by default). After upload it waits for CE analysis and prints open BLOCKER / hotspot counts.

## Pre-PR checklist

1. `run-scan.ps1` (single step — no separate UI coverage command)
2. Open dashboard → quality gate **green on new code**
3. Commit changes (blame/new-code metrics need SCM)

Dashboard: `http://localhost:9005/dashboard?id=rfp-master`

## Quality gate (new code)

`configure-quality-gate.ps1` (run from `setup-enterprise.ps1`) assigns a gate focused on **new code**:

- No new blocker/critical vulnerabilities
- No new blocker/critical code smells
- New code coverage ≥ 60% (adjust in script if needed)
- New code period: previous version

Legacy debt does not block incremental fixes.

## Troubleshooting

### MCP server errored in Cursor

1. Confirm CE is up: `.\scripts\sonar\verify-connection.ps1`
2. Re-run `.\scripts\sonar\configure-cursor-mcp.ps1`
3. Use `http://host.docker.internal:9005` for `SONARQUBE_URL` (not `localhost`) in Docker MCP
4. Restart sonarqube MCP in Cursor Settings

### `analyze_file_list` unavailable

- Install SonarLint extension
- Set `SONARQUBE_IDE_PORT` (64120–64130) in `mcp.json`
- Reload window; confirm SonarLint is running

### Token expired

1. Set `SONAR_ADMIN_PASSWORD` in `.env.sonar`
2. `.\scripts\sonar\bootstrap-local.ps1` (revoke old token in UI if needed)
3. `.\scripts\sonar\configure-cursor-mcp.ps1` + restart MCP

### Dashboard shows stale issues after fixes

Expected during editing. Layers 1–2 reflect fixes immediately; run `run-scan.ps1` to sync the server.

### Missing UI coverage

`sonar-project.properties` expects `ui/coverage/lcov.info`. `run-scan.ps1` generates it by default. Use `-SkipUi` only when you intentionally skip the UI layer.

## Out of scope

- GitHub Actions / Jenkins against localhost CE
- SonarCloud or SonarQube Enterprise Server (this doc is CE-only)

MCP setup details: [`.cursor/SONARQUBE_MCP_SETUP.md`](../.cursor/SONARQUBE_MCP_SETUP.md).
