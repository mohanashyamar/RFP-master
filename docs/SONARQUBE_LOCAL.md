# SonarQube Community (local)

Local instance: **http://localhost:9005** (port changed from 9000 in `conf/sonar.properties`).

| Item | Value |
|------|--------|
| Project key | `rfp-master` |
| Git remote | `https://github.com/mohanashyamar/RFP-master.git` |
| Scanner config | [`sonar-project.properties`](../sonar-project.properties) |

## 1. Server base URL (one-time)

SonarQube needs a public-facing base URL for GitHub App callbacks and correct links:

```powershell
.\scripts\sonar\patch-sonar-properties.ps1
# Then fully restart SonarQube (stop Java process, start again).
```

## 2. Bootstrap project + token

Do **not** commit credentials. Use `.env.sonar` (gitignored):

```powershell
copy .env.sonar.example .env.sonar
# Edit .env.sonar: SONAR_ADMIN_PASSWORD=...
.\scripts\sonar\bootstrap-local.ps1 -RunScan
```

This creates project `rfp-master`, writes `SONAR_TOKEN` to `.env.sonar`, and runs `sonarsource/sonar-scanner-cli` via Docker.

Manual scan:

```powershell
$env:SONAR_TOKEN = "<user token from SonarQube UI>"
docker run --rm `
  -e SONAR_HOST_URL=http://host.docker.internal:9005 `
  -e SONAR_TOKEN=$env:SONAR_TOKEN `
  -v "${PWD}:/usr/src" `
  sonarsource/sonar-scanner-cli:latest
```

## 3. Cursor MCP (local instead of SonarCloud)

The Docker MCP image must reach the host on port 9005:

```powershell
.\scripts\sonar\configure-cursor-mcp.ps1
```

Then **Cursor → Settings → MCP → sonarqube → Restart**.

| Variable | Local value |
|----------|-------------|
| `SONARQUBE_URL` | `http://host.docker.internal:9005` |
| `SONARQUBE_TOKEN` | User token (`squ_…`) from bootstrap or UI |
| `SONARQUBE_ORG` | Remove for local CE (not used) |

SonarCloud config remains documented in [`.cursor/SONARQUBE_MCP_SETUP.md`](../.cursor/SONARQUBE_MCP_SETUP.md).

## 4. GitHub — import repositories (Community Edition)

CE supports **main branch only** and can **import repos** via a **GitHub App** (not `sonar.properties`).

### 4.1 Create GitHub App

1. GitHub → **Settings → Developer settings → GitHub Apps → New GitHub App**
2. **Homepage URL:** `http://localhost:9005` (or your tunnel URL if using one)
3. **Callback URL:** `http://localhost:9005/oauth2/callback/github`
4. **Webhook:** optional for local; GitHub cannot reach `localhost` without [a tunnel](https://docs.github.com/en/webhooks/using-webhooks/delivering-webhooks-to-private-systems). For import-only, webhook can stay inactive.
5. **Repository permissions:** Metadata (read), Contents (read), Pull requests (read & write), Commit statuses (read), Checks (read & write) — per [SonarQube GitHub integration](https://docs.sonarsource.com/sonarqube-server/latest/devops-platform-integration/github-integration/).
6. Generate and download **private key** (`.pem`).

### 4.2 Install app

Install the app on account/org **mohanashyamar** and grant access to **RFP-master** (and other repos to scan).

### 4.3 SonarQube UI

1. **http://localhost:9005** → **Administration → Configuration → General Settings → DevOps Platform Integrations → GitHub**
2. **Create configuration** — App ID, Client ID, Client secret, private key PEM
3. **Projects → Create project → From GitHub** — pick `mohanashyamar/RFP-master`
4. Or bind existing `rfp-master`: **Project Settings → DevOps Platform Integration → GitHub**

### 4.4 GitHub authentication (optional)

**Administration → Configuration → Authentication → GitHub** — same app or a dedicated auth-only app for “Sign in with GitHub”.

## 5. SonarLint (IDE)

Keep SonarCloud binding in [`.sonarlint/connectedMode.json`](../.sonarlint/connectedMode.json) for cloud, or switch VS Code/Cursor to local:

```json
{
  "sonarQubeUri": "http://localhost:9005",
  "projectKey": "rfp-master"
}
```

Generate a token under **My Account → Security** and add a **SonarQube (local)** connection in SonarLint settings.

## 6. Edition limits (CE)

| Feature | CE |
|---------|-----|
| Main branch analysis | Yes |
| PR / branch analysis | Developer Edition+ |
| Quality gate on GitHub PRs | Developer Edition+ |
| Import from GitHub | Yes (GitHub App) |

## 7. Install path (this machine)

```
%USERPROFILE%\Downloads\sonarqube-26.5.0.122743 (1)\sonarqube-26.5.0.122743\
```

Logs: `logs\sonar.log`, `web.log`, `ce.log`, `es.log`.
