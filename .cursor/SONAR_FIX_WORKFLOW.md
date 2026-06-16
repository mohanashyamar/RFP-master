# Sonar fix workflow (agents + MCP)

Use this loop when resolving SonarQube findings on project **`rfp-master`** (local CE).

## Prerequisites

- SonarQube CE running (`scripts/sonar/start-local.ps1`)
- MCP **sonarqube** green in Cursor (see `docs/SONARQUBE_LOCAL.md`)
- SonarLint extension with IDE bridge (`SONARQUBE_IDE_PORT`)

## Per-file loop

```
1. search_my_sonarqube_projects          → confirm rfp-master
2. search_sonar_issues_in_projects       → backlog (or export-open-issues.ps1)
3. toggle_automatic_analysis(enabled=true)   → keep ON during fix session
4. For each issue:
     a. Edit file
     b. analyze_file_list([absolute path])  → verify rule cleared locally
5. run-scan.ps1 (human or scripted)      → sync CE dashboard
6. toggle_automatic_analysis(enabled=true) → leave enabled (default)
```

## Verification layers

| Check | Tool | When |
|-------|------|------|
| Local rule cleared | `analyze_file_list` | After each file |
| Server issue closed | Dashboard / `search_sonar_issues_in_projects` | **After** `run-scan.ps1` only |
| Quality gate | CE UI or `get_project_quality_gate_status` | After scan |

Do **not** use `search_sonar_issues_in_projects` to verify mid-session fixes — the server lags until layer 3 scan.

## False positives

Use `change_sonar_issue_status` only when a finding is confirmed false positive (document reason in PR). Prefer fixing or `@SuppressWarnings` / `# noqa` only when justified by rule docs.

## Fallback without IDE bridge

If `analyze_file_list` is unavailable, use `analyze_code_snippet` with `filePath` (project-relative) and `projectKey=rfp-master`.

## End of batch

Remind the developer:

```powershell
.\scripts\sonar\run-scan.ps1
```

One command runs Python + UI coverage, uploads to CE, waits for analysis, and prints blocker/hotspot counts. Use `-SkipUi` only when UI is out of scope.

Dashboard: `http://localhost:9005/dashboard?id=rfp-master`
