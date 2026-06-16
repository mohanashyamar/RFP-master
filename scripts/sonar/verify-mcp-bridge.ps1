# Validate MCP SonarQube + IDE bridge configuration (SonarLint extension required for layer 2).
param(
    [string]$McpJsonPath = "$env:USERPROFILE\.cursor\mcp.json",
    [int]$ExpectedIdePort = 0
)
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\_sonar-env.ps1"
$env = Import-SonarEnv
& "$PSScriptRoot\verify-connection.ps1" -SonarHostUrl $env["SONAR_HOST_URL"] -ProjectKey $env["SONAR_PROJECT_KEY"]
$issues = @()
if (-not (Test-Path $McpJsonPath)) {
    $issues += "Missing $McpJsonPath - run configure-cursor-mcp.ps1"
} else {
    $config = Get-Content $McpJsonPath -Raw | ConvertFrom-Json
    $sq = $config.mcpServers.sonarqube
    if (-not $sq) {
        $issues += "mcpServers.sonarqube not defined in mcp.json"
    } else {
        $mcpUrl = $sq.env.SONARQUBE_URL
        if ($mcpUrl -match 'localhost|127\.0\.0\.1') {
            $issues += "SONARQUBE_URL is $mcpUrl - Docker MCP should use http://host.docker.internal:9005"
        }
        if (-not $sq.env.SONARQUBE_TOKEN) {
            $issues += "SONARQUBE_TOKEN missing in mcp.json env"
        }
        $idePort = $sq.env.SONARQUBE_IDE_PORT
        if (-not $idePort) {
            $issues += "SONARQUBE_IDE_PORT missing - analyze_file_list will not work"
        } else {
            Write-Host "MCP IDE bridge port: $idePort"
            if ($ExpectedIdePort -gt 0 -and [string]$ExpectedIdePort -ne [string]$idePort) {
                $issues += "Expected SONARQUBE_IDE_PORT=$ExpectedIdePort but mcp.json has $idePort"
            }
        }
        $argsText = ($sq.args | ForEach-Object { $_ }) -join ' '
        if ($argsText -notmatch 'SONARQUBE_IDE_PORT') {
            $issues += "Docker args do not pass -e SONARQUBE_IDE_PORT - run configure-cursor-mcp.ps1"
        }
    }
}
Write-Host ""
Write-Host "SonarLint / IDE bridge (manual checks):"
Write-Host "  1. SonarLint extension installed in Cursor"
Write-Host "  2. Connected to local-sonarqube -> $($env['SONAR_HOST_URL']) project $($env['SONAR_PROJECT_KEY'])"
Write-Host "  3. Developer: Reload Window after MCP restart"
Write-Host "  4. Agent: call toggle_automatic_analysis(enabled=true) then analyze_file_list on a known file"
if ($issues.Count -gt 0) {
    Write-Host ""
    Write-Warning "MCP bridge configuration issues:"
    foreach ($item in $issues) { Write-Warning "  - $item" }
    throw "Fix MCP bridge configuration before using live analysis tools."
}
Write-Host ""
Write-Host "MCP bridge configuration OK (restart sonarqube MCP if you changed mcp.json)."
