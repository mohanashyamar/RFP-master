# SonarQube MCP (Docker) — setup



The SonarQube MCP server runs via Docker (`mcp/sonarqube`). It is a **bridge** to an existing

SonarQube instance — it does **not** run SonarQube Community Edition itself.



Configuration lives in **global** Cursor settings:



`%USERPROFILE%\.cursor\mcp.json` → `mcpServers.sonarqube`



Committed template: [`.cursor/mcp.sonar.example.json`](mcp.sonar.example.json).  

Full runbook: [`docs/SONARQUBE_LOCAL.md`](../docs/SONARQUBE_LOCAL.md).  

Agent fix loop: [`.cursor/SONAR_FIX_WORKFLOW.md`](SONAR_FIX_WORKFLOW.md).



## Required environment variables (container)



| Variable | Purpose |

|----------|---------|

| `SONARQUBE_TOKEN` | SonarQube **user** token (not project token) |

| `SONARQUBE_URL` | SonarQube server URL (see below) |

| `SONARQUBE_ORG` | SonarCloud org only — **omit for local CE** |

| `SONARQUBE_IDE_PORT` | **Required for live analysis** — SonarLint bridge (64120–64130) |



**Do not use** `SONARQUBE_CLOUD_URL` — the Docker image does not read it.



## IDE bridge (live analysis)



Tools `analyze_file_list` and `toggle_automatic_analysis` connect to **SonarQube for IDE** (SonarLint extension) via `SONARQUBE_IDE_PORT`.



1. Install **SonarLint** in Cursor.

2. Optional: SonarLint **“Setup MCP Server”** quick action (may set port ≠ 64120).

3. Run `.\scripts\sonar\configure-cursor-mcp.ps1` — writes URL, token, and `-IdePort` into `mcp.json`.

4. Restart sonarqube MCP; reload Cursor window.



Without the bridge, MCP falls back to `analyze_code_snippet` (no per-save automatic analysis).



## After changing `mcp.json`



1. **Cursor** → **Settings** → **MCP**

2. Find **sonarqube** → **Restart** (or disable → enable)

3. Confirm status is green, not “errored”



## Local SonarQube CE (recommended)



SonarQube CE runs from a **ZIP install** on the host — there is no CE server Docker image.



| Variable | Local value |

|----------|-------------|

| `SONARQUBE_URL` | `http://host.docker.internal:9005` |

| `SONARQUBE_TOKEN` | User token from `.env.sonar` or bootstrap |

| `SONARQUBE_IDE_PORT` | `64120` (override in `.env.sonar`) |

| `SONARQUBE_ORG` | Omit for local CE |



```powershell

.\scripts\sonar\setup-enterprise.ps1

```



Or step-by-step:



```powershell

.\scripts\sonar\start-local.ps1

.\scripts\sonar\bootstrap-local.ps1

.\scripts\sonar\configure-quality-gate.ps1

.\scripts\sonar\configure-cursor-mcp.ps1

.\scripts\sonar\configure-sonarlint-local.ps1

.\scripts\sonar\verify-connection.ps1

.\scripts\sonar\verify-mcp-bridge.ps1

```



Project key: **`rfp-master`**.



SonarLint: workspace binding in `.sonarlint/connectedMode.json` and `.vscode/settings.json`. Token via `configure-sonarlint-local.ps1` (user settings, not committed).



## Verify Docker MCP locally



```powershell

docker pull mcp/sonarqube

docker run --rm -i `

  -e SONARQUBE_TOKEN=<token> `

  -e SONARQUBE_URL=http://host.docker.internal:9005 `

  -e SONARQUBE_IDE_PORT=64120 `

  mcp/sonarqube

```



Press Ctrl+C to stop (stdio MCP waits for JSON-RPC on stdin).



## Security



- Keep the token only in `mcp.json` or `.env.sonar` — never commit it to git.

- Rotate the token if it was ever shared or logged.


