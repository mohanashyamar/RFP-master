#Requires -Version 5.1
<#
.SYNOPSIS
  One-command setup from an unzipped repo: env, build images, start dev stack.

.EXAMPLE
  .\setup.ps1

.EXAMPLE
  .\scripts\docker\setup-from-zip.ps1 -NoBrowser -IncludeJina
#>
param(
    [switch]$NoBrowser,
    [int]$TimeoutSec = 1200,
    [switch]$Stop,
    [switch]$Clean,
    [switch]$SkipBuild,
    [switch]$IncludeJina
)

$ErrorActionPreference = "Stop"

$SmartdRoot = Resolve-Path (Join-Path $PSScriptRoot "..\..")
Set-Location $SmartdRoot

$SmartdTimeoutSec = $TimeoutSec
$SmartdNoBrowser = $NoBrowser
. (Join-Path $SmartdRoot "scripts\docker\compose-stack-common.ps1")
$SmartdComposeArgs = Get-SmartdDevComposeFileArgs
if ($IncludeJina) {
    $SmartdComposeArgs += "--profile", "model-jina"
}

if ($Stop) {
    Invoke-SmartdComposeTeardown
    Write-Host "Stack stopped."
    exit 0
}
if ($Clean) {
    $confirm = Read-Host "Remove containers and ALL named volumes (Chroma, postgres)? Model weights in .data/ are kept unless you delete that folder. [y/N]"
    if ($confirm -match '^[yY]') {
        Invoke-SmartdComposeTeardown -WithVolumes
        Write-Host "Stack stopped and volumes removed."
    } else {
        Write-Host "Cancelled."
    }
    exit 0
}

Write-Host "SmartD setup from ZIP (local build, no registry)."
Write-Host "Prerequisites: Docker Desktop running, Python 3.11+, ~16-24 GB RAM recommended."
Write-Host "First run: 20-45 minutes (image build + optional model download)."
Write-Host ""

Test-SmartdDockerAvailable
Test-SmartdPythonAvailable
Install-SmartdPythonBootstrap
Warn-SmartdLowMemory
Invoke-SmartdDevEnvSync
Invoke-SmartdDevPreflight
Show-SmartdModelCacheHint

$composeEnv = Get-SmartdComposeEnvFileArgs
if (-not $SkipBuild) {
    Invoke-SmartdDevImageBuild -IncludeJina:$IncludeJina
}

Write-Host "Starting dev stack..."
docker compose @SmartdComposeArgs @composeEnv up -d --build --wait --wait-timeout $TimeoutSec
if ($LASTEXITCODE -ne 0) {
    Write-Host "compose --wait failed or timed out; checking health manually..."
    Wait-SmartdStackHealthy
}
Show-SmartdStackSuccess -StopHint ".\setup.ps1 -Stop" -FreshHint ".\setup.ps1"
