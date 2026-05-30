# SonarQube Community Edition — local setup (no Docker server)

SonarQube **Community Edition** is **not** run from a Docker image on this machine. Use the
[ZIP install](https://www.sonarsource.com/products/sonarqube/downloads/) and the scripts under
`scripts/sonar/`.

| Component | How it runs |
|-----------|-------------|
| **SonarQube CE server** | Local ZIP → `StartSonar.bat` (port **9005**) |
| **Project scan** | Native `sonar-scanner` CLI, or `-UseDocker` with `sonarsource/sonar-scanner-cli` |
| **IDE analysis** | SonarLint extension (connected to local server) |
| **Cursor MCP** | Optional Docker image `mcp/sonarqube` (bridge only — talks to host SonarQube) |

There is **no** `sonarqube:community` server container in this workflow.

## One-time setup

1. **Install SonarQube CE** — use the [ZIP install](https://www.sonarsource.com/products/sonarqube/downloads/).
   If the path contains parentheses (e.g. `Downloads\...(1)\...`), run once:

   ```powershell
   .\scripts\sonar\rehome-install.ps1
   ```

   This copies the install to `C:\sonarqube` and updates `.env.sonar`.

2. **Copy env file** and set admin password (change default `admin`/`admin` in the UI first if needed):

   ```powershell
   Copy-Item .env.sonar.example .env.sonar
   # Edit .env.sonar — set SONAR_ADMIN_PASSWORD and optionally SONAR_HOME
   ```

3. **Patch server URL** (if not already set):

   ```powershell
   .\scripts\sonar\patch-sonar-properties.ps1
   ```

4. **Start SonarQube**:

   ```powershell
   .\scripts\sonar\start-local.ps1
   ```

   UI: http://localhost:9005

5. **Create project + token**:

   ```powershell
   .\scripts\sonar\bootstrap-local.ps1
   ```

6. **Point Cursor MCP at local instance** (optional):

   ```powershell
   .\scripts\sonar\configure-cursor-mcp.ps1
   ```

   Then restart the **sonarqube** MCP server in Cursor → Settings → MCP.

7. **SonarLint in VS Code / Cursor** — `.vscode/settings.json` is set for local project `rfp-master`.
   Open Command Palette → **SonarLint: Update all project bindings to match workspace configuration**.

## Run a full scan

Native scanner (preferred):

```powershell
# Install sonar-scanner once — extract zip to .tools/sonar-scanner, then in .env.sonar:
# SONAR_SCANNER_HOME=D:\Workspace\RFP-master\.tools\sonar-scanner

.\scripts\sonar\run-scan.ps1
```

Without native scanner, use the scanner CLI image (not the CE server):

```powershell
.\scripts\sonar\run-scan.ps1 -UseDocker
```

Dashboard: http://localhost:9005/dashboard?id=rfp-master

## Daily workflow

```powershell
.\scripts\sonar\start-local.ps1          # if not already UP
.\scripts\sonar\run-scan.ps1             # after meaningful changes
.\scripts\sonar\stop-local.ps1           # optional shutdown
```

## Configuration files

| File | Purpose |
|------|---------|
| `sonar-project.properties` | Scanner source/test paths and exclusions |
| `.env.sonar` | Host URL, token, `SONAR_HOME`, admin creds (gitignored) |
| `.vscode/settings.json` | SonarLint → local connection `local-sonarqube` |
| `.sonarlint/connectedMode.json` | SonarCloud (legacy; not used for local CE) |

## Troubleshooting

- **Port 9005 not responding** — check `%SONAR_HOME%\logs\web.log` and ensure JDK 17+ is on `PATH`.
- **`StartSonar.bat was unexpected at this time`** — your `SONAR_HOME` path contains parentheses (e.g. `Downloads\...(1)\...`). Either move the ZIP install to `C:\sonarqube` or use `start-local.ps1`, which launches Java directly.
- **MCP errored** — SonarQube must be UP; MCP uses `http://host.docker.internal:9005` from Docker.
- **Scanner not found** — set `SONAR_SCANNER_HOME` or use `-UseDocker`.
- **Token auth fails** — use a **user** token from My Account → Security, not a project token.

See also: [`.cursor/SONARQUBE_MCP_SETUP.md`](../.cursor/SONARQUBE_MCP_SETUP.md).
