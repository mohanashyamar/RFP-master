# SonarQube MCP (Docker) — setup

The SonarQube MCP server runs via Docker (`mcp/sonarqube`). It is a **bridge** to an existing
SonarQube instance — it does **not** run SonarQube Community Edition itself.

Configuration lives in **global** Cursor settings:

`%USERPROFILE%\.cursor\mcp.json` → `mcpServers.sonarqube`

## Required environment variables (container)

| Variable | Purpose |
|----------|---------|
| `SONARQUBE_TOKEN` | SonarQube **user** token (not project token) |
| `SONARQUBE_URL` | SonarQube server URL (see below) |
| `SONARQUBE_ORG` | SonarCloud org only — **omit for local CE** |
| `SONARQUBE_IDE_PORT` | Optional — SonarLint bridge (64120–64130) |

**Do not use** `SONARQUBE_CLOUD_URL` — the Docker image does not read it.

## After changing `mcp.json`

1. **Cursor** → **Settings** → **MCP**
2. Find **sonarqube** → **Restart** (or disable → enable)
3. Confirm status is green, not “errored”

## Local SonarQube CE (recommended on this machine)

Full steps: [`docs/SONARQUBE_LOCAL.md`](../docs/SONARQUBE_LOCAL.md).

SonarQube CE runs from a **ZIP install** on the host — there is no CE server Docker image.

| Variable | Local value |
|----------|-------------|
| `SONARQUBE_URL` | `http://host.docker.internal:9005` |
| `SONARQUBE_TOKEN` | User token from local UI or `scripts/sonar/bootstrap-local.ps1` |
| `SONARQUBE_ORG` | Omit for local CE |

```powershell
.\scripts\sonar\start-local.ps1
.\scripts\sonar\bootstrap-local.ps1
.\scripts\sonar\configure-cursor-mcp.ps1
.\scripts\sonar\configure-sonarlint-local.ps1
.\scripts\sonar\verify-connection.ps1
```

Project key: **`rfp-master`**.

SonarLint (IDE): workspace binding uses connection `local-sonarqube` → `http://localhost:9005` in `.vscode/settings.json`. When SonarQube requires auth, add the same user token from `.env.sonar` in **SonarLint → Add SonarQube Connection** (stored in IDE secrets, not committed).

## Verify Docker MCP locally

```powershell
docker pull mcp/sonarqube
docker run --rm -i -e SONARQUBE_TOKEN=<token> -e SONARQUBE_URL=http://host.docker.internal:9005 mcp/sonarqube
```

Press Ctrl+C to stop (stdio MCP waits for JSON-RPC on stdin).

## Security

- Keep the token only in `mcp.json` or `.env.sonar` — never commit it to git.
- Rotate the token if it was ever shared or logged.
