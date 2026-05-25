# SonarQube MCP (Docker) — setup

The SonarQube MCP server runs via Docker (`mcp/sonarqube`). Configuration lives in **global** Cursor settings:

`%USERPROFILE%\.cursor\mcp.json` → `mcpServers.sonarqube`

## Required environment variables (container)

| Variable | Purpose |
|----------|---------|
| `SONARQUBE_TOKEN` | SonarCloud **user** token (not project token) |
| `SONARQUBE_ORG` | Organization key (`mohanashyamar`) |
| `SONARQUBE_URL` | `https://sonarcloud.io` (EU) or `https://sonarqube.us` (US) |
| `SONARQUBE_IDE_PORT` | Optional — SonarLint bridge (64120–64130) |

**Do not use** `SONARQUBE_CLOUD_URL` — the Docker image does not read it.

## After changing `mcp.json`

1. **Cursor** → **Settings** → **MCP**
2. Find **sonarqube** → **Restart** (or disable → enable)
3. Confirm status is green, not “errored”

## Verify Docker locally

```powershell
docker pull mcp/sonarqube
# Should print: "SonarQube MCP Server - Backend service initialized"
docker run --rm -i -e SONARQUBE_TOKEN=<token> -e SONARQUBE_ORG=mohanashyamar -e SONARQUBE_URL=https://sonarcloud.io mcp/sonarqube
```

Press Ctrl+C to stop (stdio MCP waits for JSON-RPC on stdin).

## SonarCloud project key (this repo)

- **SonarCloud:** `mohanashyamar_RFP-master` (see `.vscode/settings.json` / `.sonarlint/connectedMode.json`)

## Local SonarQube CE (this machine)

Full steps: [`docs/SONARQUBE_LOCAL.md`](../docs/SONARQUBE_LOCAL.md).

| Variable | Local value |
|----------|-------------|
| `SONARQUBE_URL` | `http://host.docker.internal:9005` |
| `SONARQUBE_TOKEN` | User token from local UI or `scripts/sonar/bootstrap-local.ps1` |
| `SONARQUBE_ORG` | Omit for local CE |

```powershell
.\scripts\sonar\bootstrap-local.ps1
.\scripts\sonar\configure-cursor-mcp.ps1
```

Project key: **`rfp-master`**.

## Security

- Keep the token only in `mcp.json` or OS env — never commit it to git.
- Rotate the token on SonarCloud if it was ever shared or logged.
