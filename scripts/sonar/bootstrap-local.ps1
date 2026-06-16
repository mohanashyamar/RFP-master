# Bootstrap local SonarQube CE: validate auth, ensure project exists, optional scan.
param(
    [string]$SonarHostUrl = "http://localhost:9005",
    [string]$ProjectKey = "rfp-master",
    [string]$ProjectName = "RAG Studio",
    [string]$AdminUser = $env:SONAR_ADMIN_USER,
    [string]$AdminPassword = $env:SONAR_ADMIN_PASSWORD,
    [string]$TokenName = "cursor-mcp-local",
    [switch]$RunScan,
    [switch]$SkipToken
)
$ErrorActionPreference = "Stop"
if (-not $AdminUser) { $AdminUser = "admin" }
if (-not $AdminPassword) {
    $envFile = Join-Path $PSScriptRoot "..\..\.env.sonar"
    if (Test-Path $envFile) {
        Get-Content $envFile | ForEach-Object {
            if ($_ -match '^\s*SONAR_ADMIN_PASSWORD=(.+)$') { $AdminPassword = $matches[1].Trim() }
            if ($_ -match '^\s*SONAR_ADMIN_USER=(.+)$') { $AdminUser = $matches[1].Trim() }
        }
    }
}
if (-not $AdminPassword) {
    throw "Set SONAR_ADMIN_PASSWORD env var or add it to .env.sonar"
}
$pair = "${AdminUser}:${AdminPassword}"
$b64 = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes($pair))
$headers = @{ Authorization = "Basic $b64" }
$validate = Invoke-RestMethod -Uri "$SonarHostUrl/api/authentication/validate" -Headers $headers
if (-not $validate.valid) { throw "SonarQube authentication failed for user $AdminUser" }
Write-Host "Authenticated to $SonarHostUrl"
$search = Invoke-RestMethod -Uri "$SonarHostUrl/api/projects/search?projects=$ProjectKey" -Headers $headers
if (-not $search.components) {
    Invoke-RestMethod -Method Post -Uri "$SonarHostUrl/api/projects/create?project=$ProjectKey&name=$([uri]::EscapeDataString($ProjectName))&mainBranch=main" -Headers $headers | Out-Null
    Write-Host "Created project $ProjectKey"
} else {
    Write-Host "Project $ProjectKey already exists"
}
if ($SkipToken) { return }
$existing = Invoke-RestMethod -Uri "$SonarHostUrl/api/user_tokens/search" -Headers $headers
$hasToken = @($existing.userTokens) | Where-Object { $_.name -eq $TokenName }
if ($hasToken) {
    Write-Warning "Token '$TokenName' already exists. Revoke it in SonarQube UI (My Account -> Security) or set SONAR_TOKEN in .env.sonar manually."
    if ($env:SONAR_TOKEN) { $token = $env:SONAR_TOKEN } else { return }
} else {
    $tokenResp = Invoke-RestMethod -Method Post -Uri "$SonarHostUrl/api/user_tokens/generate" -Headers $headers -Body @{ name = $TokenName; type = "USER_TOKEN" }
    $token = $tokenResp.token
}
$envPath = Join-Path $PSScriptRoot "..\..\.env.sonar"
$existingEnv = @{}
if (Test-Path $envPath) {
    Get-Content $envPath | ForEach-Object {
        if ($_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$') { $existingEnv[$matches[1]] = $matches[2].Trim() }
    }
}
$lines = @(
    "SONAR_HOST_URL=$SonarHostUrl",
    "SONAR_PROJECT_KEY=$ProjectKey",
    "SONAR_TOKEN=$token",
    "SONAR_ADMIN_USER=$AdminUser"
)
if ($existingEnv["SONAR_HOME"]) { $lines += "SONAR_HOME=$($existingEnv['SONAR_HOME'])" }
if ($existingEnv["SONAR_ADMIN_PASSWORD"]) { $lines += "SONAR_ADMIN_PASSWORD=$($existingEnv['SONAR_ADMIN_PASSWORD'])" }
if ($existingEnv["SONAR_SCANNER_HOME"]) { $lines += "SONAR_SCANNER_HOME=$($existingEnv['SONAR_SCANNER_HOME'])" }
if ($existingEnv["SONARQUBE_IDE_PORT"]) { $lines += "SONARQUBE_IDE_PORT=$($existingEnv['SONARQUBE_IDE_PORT'])" }
else { $lines += "SONARQUBE_IDE_PORT=64120" }
$lines | Set-Content -Path $envPath
Write-Host "Wrote token to $envPath (gitignored). Use SONAR_TOKEN for scanner and Cursor MCP."
if (-not $RunScan) { return }
& (Join-Path $PSScriptRoot "run-scan.ps1")
