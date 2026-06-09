# Provision tenant namespace (P3-04). Requires kubectl and Python on PATH.
param(
    [Parameter(Mandatory = $true)]
    [string]$OrgId,
    [ValidateSet("starter", "growth", "enterprise")]
    [string]$Tier = "starter",
    [string]$PlatformNamespace = "default",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$Root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$env:ROOT = $Root
$env:ORG_ID = $OrgId
$env:TIER = $Tier
$env:PLATFORM_NAMESPACE = $PlatformNamespace
if ($DryRun) { $env:DRY_RUN = "1" }

& bash "$Root/scripts/k8s/provision-tenant.sh"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
