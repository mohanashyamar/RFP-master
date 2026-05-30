# Move or copy SonarQube CE to a path without spaces/parentheses (required on Windows).
param(
    [string]$SourceHome = "$env:USERPROFILE\Downloads\sonarqube-26.5.0.122743 (1)\sonarqube-26.5.0.122743",
    [string]$TargetHome = "C:\sonarqube",
    [switch]$CopyOnly
)
$ErrorActionPreference = "Stop"
if (-not (Test-Path $SourceHome)) {
    throw "Source not found: $SourceHome"
}
if (Test-Path $TargetHome) {
    Write-Host "Target already exists: $TargetHome"
} else {
    Write-Host "Copying SonarQube to $TargetHome (one-time, may take a few minutes)..."
    if (-not (Test-Path $TargetHome)) {
        New-Item -ItemType Directory -Path $TargetHome -Force | Out-Null
    }
    robocopy $SourceHome $TargetHome /E /COPY:DAT /R:1 /W:1 /NFL /NDL /NJH /NJS /nc /ns /np | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed with exit code $LASTEXITCODE" }
    Write-Host "Copy complete."
}
$envFile = Join-Path (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path ".env.sonar"
$lines = @()
if (Test-Path $envFile) { $lines = Get-Content $envFile }
$updated = $false
$newLines = foreach ($line in $lines) {
    if ($line -match '^\s*SONAR_HOME=') {
        $updated = $true
        "SONAR_HOME=$TargetHome"
    } else { $line }
}
if (-not $updated) { $newLines += "SONAR_HOME=$TargetHome" }
$newLines | Set-Content $envFile
Write-Host "Updated SONAR_HOME in $envFile"
Write-Host "Next: .\scripts\sonar\start-local.ps1"
