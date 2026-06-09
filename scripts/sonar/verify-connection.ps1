# Verify local SonarQube URL, token, and project binding for MCP + SonarLint.
param(
    [string]$SonarHostUrl = "http://localhost:9005",
    [string]$ProjectKey = "rfp-master"
)
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\_sonar-env.ps1"
$env = Import-SonarEnv
if ($env["SONAR_HOST_URL"]) { $SonarHostUrl = $env["SONAR_HOST_URL"] }
if ($env["SONAR_PROJECT_KEY"]) { $ProjectKey = $env["SONAR_PROJECT_KEY"] }
$token = $env["SONAR_TOKEN"]
if (-not $token) {
    throw "SONAR_TOKEN missing. Set it in .env.sonar or run scripts/sonar/bootstrap-local.ps1."
}
try {
    $status = Invoke-RestMethod -Uri "$SonarHostUrl/api/system/status" -TimeoutSec 10
    Write-Host "Server: $SonarHostUrl status=$($status.status) version=$($status.version)"
} catch {
    throw "SonarQube is not reachable at $SonarHostUrl. Run scripts/sonar/start-local.ps1 first."
}
$headers = @{ Authorization = "Bearer $token" }
try {
    $auth = Invoke-RestMethod -Uri "$SonarHostUrl/api/authentication/validate" -Headers $headers -TimeoutSec 10
    if (-not $auth.valid) { throw "Token rejected by SonarQube." }
    Write-Host "Token: valid"
} catch {
    throw @"
SONAR_TOKEN is invalid or expired.

1. Open $SonarHostUrl and sign in as admin.
2. Set SONAR_ADMIN_PASSWORD in .env.sonar to match that password.
3. Run: powershell -File scripts/sonar/bootstrap-local.ps1
4. Run: powershell -File scripts/sonar/configure-cursor-mcp.ps1
5. Restart the sonarqube MCP server in Cursor Settings -> MCP.
6. In SonarLint, bind project rfp-master to connection local-sonarqube using the new token.
"@
}
$search = Invoke-RestMethod -Uri "$SonarHostUrl/api/projects/search?projects=$ProjectKey" -Headers $headers -TimeoutSec 10
if (-not $search.components) {
    Write-Warning "Project $ProjectKey not found. Run scripts/sonar/bootstrap-local.ps1 to create it."
} else {
    Write-Host "Project: $($search.components[0].key) ($($search.components[0].name))"
}
Write-Host "Local SonarQube connection OK."
