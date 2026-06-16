# Point global Cursor MCP SonarQube server at local instance (Docker MCP -> host SonarQube + IDE bridge).

param(

    [string]$McpJsonPath = "$env:USERPROFILE\.cursor\mcp.json",

    [string]$SonarUrl = "http://host.docker.internal:9005",

    [string]$Token = $env:SONAR_TOKEN,

    [int]$IdePort = 64120

)

$ErrorActionPreference = "Stop"

. "$PSScriptRoot\_sonar-env.ps1"

$repoRoot = Get-SonarRepoRoot

$envSonar = Import-SonarEnv

if ($envSonar["SONAR_TOKEN"] -and -not $Token) { $Token = $envSonar["SONAR_TOKEN"] }

if (-not $Token) {

    $envFile = Get-SonarEnvFile

    if (Test-Path $envFile) {

        Get-Content $envFile | ForEach-Object {

            if ($_ -match '^\s*SONAR_TOKEN=(.+)$') { $Token = $matches[1].Trim() }

        }

    }

}

if (-not $Token) { throw "Set SONAR_TOKEN or run scripts/sonar/bootstrap-local.ps1 first" }

if ($envSonar["SONARQUBE_IDE_PORT"]) {

    $parsed = 0

    if ([int]::TryParse($envSonar["SONARQUBE_IDE_PORT"], [ref]$parsed) -and $parsed -gt 0) {

        $IdePort = $parsed

    }

}

$examplePath = Join-Path $repoRoot ".cursor\mcp.sonar.example.json"

if (-not (Test-Path $McpJsonPath)) {

    if (-not (Test-Path $examplePath)) {

        throw "mcp.json not found at $McpJsonPath and no template at $examplePath"

    }

    $mcpDir = Split-Path $McpJsonPath -Parent

    if (-not (Test-Path $mcpDir)) { New-Item -ItemType Directory -Path $mcpDir -Force | Out-Null }

    Copy-Item $examplePath $McpJsonPath

    Write-Host "Created $McpJsonPath from template."

}

$config = Get-Content $McpJsonPath -Raw | ConvertFrom-Json

if (-not $config.mcpServers) {

    $config | Add-Member -NotePropertyName "mcpServers" -NotePropertyValue ([pscustomobject]@{}) -Force

}

if (-not $config.mcpServers.sonarqube) {

    $example = Get-Content $examplePath -Raw | ConvertFrom-Json

    $config.mcpServers | Add-Member -NotePropertyName "sonarqube" -NotePropertyValue $example.mcpServers.sonarqube -Force

    Write-Host "Scaffolded mcpServers.sonarqube from template."

}

$config.mcpServers.sonarqube.command = "docker"

$config.mcpServers.sonarqube.args = @(

    "run",

    "-i",

    "--rm",

    "-e", "SONARQUBE_URL",

    "-e", "SONARQUBE_TOKEN",

    "-e", "SONARQUBE_IDE_PORT",

    "mcp/sonarqube"

)

$config.mcpServers.sonarqube.env = [pscustomobject]@{

    SONARQUBE_URL       = $SonarUrl

    SONARQUBE_TOKEN     = $Token

    SONARQUBE_IDE_PORT  = [string]$IdePort

}

$config | ConvertTo-Json -Depth 10 | Set-Content $McpJsonPath -Encoding UTF8

Write-Host "Updated sonarqube MCP in $McpJsonPath"

Write-Host "  SONARQUBE_URL=$SonarUrl"

Write-Host "  SONARQUBE_IDE_PORT=$IdePort"

Write-Host "Restart the sonarqube MCP server in Cursor Settings -> MCP."

