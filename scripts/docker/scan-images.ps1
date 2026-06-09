#Requires -Version 5.1
<#
.SYNOPSIS
  Scan SmartD images with Trivy (OS + app). Fails on HIGH/CRITICAL by default.

.EXAMPLE
  .\scripts\docker\scan-images.ps1
  .\scripts\docker\scan-images.ps1 -Tag local -IncludeLow
#>
param(
    [string]$Tag = "local",
    [switch]$IncludeLow,
    [switch]$IgnoreUnfixed = $false
)

$ErrorActionPreference = "Stop"
if (-not (Get-Command trivy -ErrorAction SilentlyContinue)) {
    throw "Install Trivy: https://aquasecurity.github.io/trivy/latest/getting-started/installation/"
}

$root = git rev-parse --show-toplevel 2>$null
if (-not $root) {
    $root = (Get-Location).Path
}
$trivyIgnore = Join-Path $root ".trivyignore"

$images = @(
    "smartd-api-cpu:$Tag",
    "smartd-embed-server:$Tag",
    "smartd-rerank-server:$Tag",
    "smartd-ui:$Tag"
)

$severity = if ($IncludeLow) { "UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL" } else { "HIGH,CRITICAL" }

foreach ($image in $images) {
    Write-Host "`n=== $image ===" -ForegroundColor Cyan
    $timeout = if ($image -like "*embed-server*" -or $image -like "*rerank-server*") { "45m" } else { "15m" }
    $unfixed = if ($IgnoreUnfixed) { "--ignore-unfixed" } else { $null }
    $trivyArgs = @("image", "--scanners", "vuln", "--severity", $severity, "--timeout", $timeout, "--ignorefile", $trivyIgnore, $unfixed, $image) | Where-Object { $_ }
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & trivy @trivyArgs 2>&1 | ForEach-Object { Write-Host $_ }
    $exitCode = $LASTEXITCODE
    $ErrorActionPreference = $prevEap
    if ($exitCode -ne 0) {
        throw "Trivy failed for $image (exit $exitCode). If the log mentions cache lock, wait and retry; otherwise review HIGH/CRITICAL findings above."
    }
}

Write-Host "`nScan complete." -ForegroundColor Green
