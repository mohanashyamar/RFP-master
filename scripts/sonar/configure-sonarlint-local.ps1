# Align Cursor SonarLint with local SonarQube CE (remove stale http-localhost-9005 binding).
param(
    [string]$UserSettingsPath = "$env:APPDATA\Cursor\User\settings.json",
    [string]$SonarHostUrl = "http://localhost:9005",
    [string]$ConnectionId = "local-sonarqube",
    [string]$ProjectKey = "rfp-master",
    [string]$Token = $env:SONAR_TOKEN
)
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\_sonar-env.ps1"
$env = Import-SonarEnv
if ($env["SONAR_HOST_URL"]) { $SonarHostUrl = $env["SONAR_HOST_URL"] }
if ($env["SONAR_PROJECT_KEY"]) { $ProjectKey = $env["SONAR_PROJECT_KEY"] }
if (-not $Token -and $env["SONAR_TOKEN"]) { $Token = $env["SONAR_TOKEN"] }
if (-not $Token) {
    throw "SONAR_TOKEN missing. Run scripts/sonar/bootstrap-local.ps1 after setting SONAR_ADMIN_PASSWORD in .env.sonar."
}
if (-not (Test-Path $UserSettingsPath)) {
    throw "Cursor user settings not found: $UserSettingsPath"
}
$raw = Get-Content $UserSettingsPath -Raw
if ([string]::IsNullOrWhiteSpace($raw)) { $raw = "{}" }
$config = $raw | ConvertFrom-Json
if ($null -eq $config) { $config = [pscustomobject]@{} }
$connection = [ordered]@{
    connectionId = $ConnectionId
    serverUrl    = $SonarHostUrl
    token        = $Token
}
$config | Add-Member -NotePropertyName "sonarlint.connectedMode.connections.sonarqube" -NotePropertyValue @($connection) -Force
$config | Add-Member -NotePropertyName "sonarlint.connectedMode.connections.sonarcloud" -NotePropertyValue @() -Force
$config | Add-Member -NotePropertyName "sonarlint.connectedMode.project" -NotePropertyValue ([ordered]@{
    connectionId = $ConnectionId
    projectKey   = $ProjectKey
}) -Force
$config | ConvertTo-Json -Depth 10 | Set-Content $UserSettingsPath -Encoding UTF8
Write-Host "Updated SonarLint in $UserSettingsPath"
Write-Host "Connection: $ConnectionId -> $SonarHostUrl (project $ProjectKey)"
Write-Host "Reload Cursor window (Ctrl+Shift+P -> Developer: Reload Window) if SonarLint still shows the old connection."
