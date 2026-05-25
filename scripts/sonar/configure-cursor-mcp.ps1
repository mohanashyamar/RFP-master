# Point global Cursor MCP SonarQube server at local instance (Docker MCP -> host SonarQube).
param(
    [string]$McpJsonPath = "$env:USERPROFILE\.cursor\mcp.json",
    [string]$SonarUrl = "http://host.docker.internal:9005",
    [string]$Token = $env:SONAR_TOKEN
)
$ErrorActionPreference = "Stop"
if (-not $Token) {
    $envSonar = Join-Path (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path ".env.sonar"
    if (Test-Path $envSonar) {
        Get-Content $envSonar | ForEach-Object {
            if ($_ -match '^\s*SONAR_TOKEN=(.+)$') { $Token = $matches[1].Trim() }
        }
    }
}
if (-not $Token) { throw "Set SONAR_TOKEN or run scripts/sonar/bootstrap-local.ps1 first" }
if (-not (Test-Path $McpJsonPath)) { throw "mcp.json not found: $McpJsonPath" }
$config = Get-Content $McpJsonPath -Raw | ConvertFrom-Json
if (-not $config.mcpServers.sonarqube) { throw "mcpServers.sonarqube missing in mcp.json" }
$config.mcpServers.sonarqube.env.SONARQUBE_URL = $SonarUrl
$config.mcpServers.sonarqube.env.SONARQUBE_TOKEN = $Token
if ($config.mcpServers.sonarqube.env.PSObject.Properties.Name -contains "SONARQUBE_ORG") {
    $config.mcpServers.sonarqube.env.PSObject.Properties.Remove("SONARQUBE_ORG")
}
$config | ConvertTo-Json -Depth 10 | Set-Content $McpJsonPath
Write-Host "Updated sonarqube MCP in $McpJsonPath"
Write-Host "Restart the sonarqube MCP server in Cursor Settings -> MCP."
