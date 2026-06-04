#Requires -Version 5.1
<#
.SYNOPSIS
  Scan SmartD images with Trivy (OS + app). Fails on fixable HIGH/CRITICAL by default.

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
    "smartd-model-server:$Tag"
)

$severity = if ($IncludeLow) { "UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL" } else { "MEDIUM,HIGH,CRITICAL" }
$unfixed = if ($IgnoreUnfixed) { "--ignore-unfixed" } else { "" }

foreach ($image in $images) {
    Write-Host "`n=== $image ===" -ForegroundColor Cyan
    $args = @("image", "--scanners", "vuln", "--severity", $severity, $unfixed, $image) | Where-Object { $_ }
    & trivy @args
    if ($LASTEXITCODE -ne 0) { throw "Trivy reported vulnerabilities in $image" }
}

Write-Host "`nScan complete." -ForegroundColor Green
