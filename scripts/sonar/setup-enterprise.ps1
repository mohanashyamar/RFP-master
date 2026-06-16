# Enterprise one-shot setup: CE server, project, quality gate, MCP, SonarLint, verification.
param(
    [switch]$SkipStart,
    [switch]$SkipBootstrap,
    [switch]$SkipQualityGate,
    [switch]$SkipMcp,
    [switch]$SkipSonarLint,
    [switch]$RunScan
)
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\_sonar-env.ps1"
$env = Import-SonarEnv
Write-Host "=== SonarQube CE enterprise setup ==="
Write-Host "Server: $($env['SONAR_HOST_URL'])  Project: $($env['SONAR_PROJECT_KEY'])"
if (-not $SkipStart) {
    Write-Host "`n[1/6] Starting SonarQube CE..."
    & "$PSScriptRoot\start-local.ps1"
    if (-not (Wait-SonarQubeUp -SonarHostUrl $env["SONAR_HOST_URL"] -TimeoutSeconds 180)) {
        throw "SonarQube did not become UP in time."
    }
} else {
    Write-Host "`n[1/6] Skipping start (-SkipStart)"
}
if (-not $SkipBootstrap) {
    Write-Host "`n[2/6] Bootstrap project and token..."
    & "$PSScriptRoot\bootstrap-local.ps1" -SonarHostUrl $env["SONAR_HOST_URL"] -ProjectKey $env["SONAR_PROJECT_KEY"]
    $env = Import-SonarEnv
} else {
    Write-Host "`n[2/6] Skipping bootstrap (-SkipBootstrap)"
}
if (-not $SkipQualityGate) {
    Write-Host "`n[3/6] Configure quality gate (new code)..."
    & "$PSScriptRoot\configure-quality-gate.ps1"
} else {
    Write-Host "`n[3/6] Skipping quality gate (-SkipQualityGate)"
}
if (-not $SkipMcp) {
    Write-Host "`n[4/6] Configure Cursor MCP..."
    & "$PSScriptRoot\configure-cursor-mcp.ps1"
} else {
    Write-Host "`n[4/6] Skipping MCP (-SkipMcp)"
}
if (-not $SkipSonarLint) {
    Write-Host "`n[5/6] Configure SonarLint (user settings)..."
    try {
        & "$PSScriptRoot\configure-sonarlint-local.ps1"
    } catch {
        Write-Warning "SonarLint configuration failed: $_"
        Write-Warning "Install SonarLint extension and re-run configure-sonarlint-local.ps1"
    }
} else {
    Write-Host "`n[5/6] Skipping SonarLint (-SkipSonarLint)"
}
Write-Host "`n[6/6] Verify connections..."
& "$PSScriptRoot\verify-connection.ps1"
try {
    & "$PSScriptRoot\verify-mcp-bridge.ps1"
} catch {
    Write-Warning "MCP bridge verification: $_"
}
if ($RunScan) {
    Write-Host "`nRunning full scan..."
    & "$PSScriptRoot\run-scan.ps1" -SkipTests
}
Write-Host ""
Write-Host "=== Setup complete ==="
Write-Host "Dashboard: $($env['SONAR_HOST_URL'])/dashboard?id=$($env['SONAR_PROJECT_KEY'])"
Write-Host ""
Write-Host "Next steps:"
Write-Host "  1. Cursor -> Settings -> MCP -> restart sonarqube"
Write-Host "  2. Ctrl+Shift+P -> Developer: Reload Window"
Write-Host "  3. Confirm MCP tools: toggle_automatic_analysis, analyze_file_list"
Write-Host "  4. Before PR: .\scripts\sonar\run-coverage.ps1 ; .\scripts\sonar\run-scan.ps1"
Write-Host ""
Write-Host "Docs: docs/SONARQUBE_LOCAL.md"
