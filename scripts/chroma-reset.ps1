#Requires -Version 5.1
<#
.SYNOPSIS
  Stop the RaaS stack and remove Docker volumes (Chroma + optional all project data).

.EXAMPLE
  .\scripts\chroma-reset.ps1
  .\scripts\chroma-reset.ps1 -AllData
#>
param(
    [switch]$AllData
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
if (-not $Root) { $Root = (Get-Location).Path }
Set-Location $Root

$Compose = @(
    "-f", "docker-compose.yml",
    "-f", "docker-compose.raas.yml"
)
$ComposeEnv = @()
if (Test-Path (Join-Path $Root ".env")) { $ComposeEnv += "--env-file", ".env" }
if (Test-Path (Join-Path $Root ".env.local")) { $ComposeEnv += "--env-file", ".env.local" }

if ($AllData) {
    $confirm = Read-Host "Remove ALL named volumes (Chroma, projects, postgres, redis)? [y/N]"
    if ($confirm -notmatch '^[yY]') {
        Write-Host "Cancelled."
        exit 0
    }
    docker compose @Compose @ComposeEnv down -v --remove-orphans
    Write-Host "Stack stopped; all named volumes removed."
    exit 0
}

$confirm = Read-Host "Remove Chroma volume (smartd-chroma-data)? Projects volume is kept. [y/N]"
if ($confirm -notmatch '^[yY]') {
    Write-Host "Cancelled."
    exit 0
}

docker compose @Compose @ComposeEnv down --remove-orphans
$vol = docker volume ls -q --filter "name=smartd-chroma-data"
if ($vol) {
    docker volume rm $vol
    Write-Host "Removed volume(s): $vol"
} else {
    Write-Host "No smartd-chroma-data volume found (may use a different compose project prefix)."
}
Write-Host "Chroma data wiped. Run 'make dev' or .\run-docker-dev.ps1 to start fresh."
