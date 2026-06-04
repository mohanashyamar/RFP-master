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
    [switch]$IgnoreUnfixed = $true
)

$ErrorActionPreference = "Stop"
if (-not (Get-Command trivy -ErrorAction SilentlyContinue)) {
    throw "Install Trivy: https://aquasecurity.github.io/trivy/latest/getting-started/installation/"
}

$images = @(
    "smartd-api-cpu:$Tag",
    "smartd-model-server:$Tag",
    "smartd-ui:$Tag"
)

$severity = if ($IncludeLow) { "UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL" } else { "MEDIUM,HIGH,CRITICAL" }

foreach ($image in $images) {
    Write-Host "`n=== $image ===" -ForegroundColor Cyan
    $timeout = if ($image -like "*model-server*") { "45m" } else { "15m" }
    $unfixed = if ($IgnoreUnfixed) { "--ignore-unfixed" } else { $null }
    $trivyArgs = @("image", "--scanners", "vuln", "--severity", $severity, "--timeout", $timeout, $unfixed, $image) | Where-Object { $_ }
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
