#Requires -Version 5.1
<#
.SYNOPSIS
  One-command setup after unzipping this repository (no Docker registry).

.DESCRIPTION
  Installs minimal Python deps, builds images locally, starts the dev stack, opens the UI.
  Requires Docker Desktop and Python 3.11+.

.EXAMPLE
  .\setup.ps1

.EXAMPLE
  .\setup.ps1 -NoBrowser -IncludeJina

.EXAMPLE
  .\setup.ps1 -Stop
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
$scriptPath = Join-Path $PSScriptRoot "scripts\docker\setup-from-zip.ps1"
if (-not (Test-Path $scriptPath)) {
    throw "Missing $scriptPath — ensure the full repository was unzipped."
}
& $scriptPath @PSBoundParameters
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
