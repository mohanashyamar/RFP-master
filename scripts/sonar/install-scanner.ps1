# Install SonarScanner CLI locally under repo/.sonar (no Docker).
param(
    [string]$Version = "8.0.1.6346"
)
$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$sonarDir = Join-Path $repoRoot ".sonar"
$scannerHome = Join-Path $sonarDir "sonar-scanner-$Version-windows-x64"
$zipPath = Join-Path $sonarDir "sonar-scanner.zip"
$downloadUrl = "https://binaries.sonarsource.com/Distribution/sonar-scanner-cli/sonar-scanner-cli-$Version-windows-x64.zip"
if (Test-Path (Join-Path $scannerHome "bin\sonar-scanner.bat")) {
    Write-Host "SonarScanner already installed at $scannerHome"
} else {
    New-Item -Path $sonarDir -ItemType Directory -Force | Out-Null
    if (Test-Path $scannerHome) {
        Remove-Item $scannerHome -Force -Recurse
    }
    Write-Host "Downloading SonarScanner $Version..."
    (New-Object System.Net.WebClient).DownloadFile($downloadUrl, $zipPath)
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::ExtractToDirectory($zipPath, $sonarDir)
    Remove-Item $zipPath -Force -ErrorAction SilentlyContinue
    if (-not (Test-Path (Join-Path $scannerHome "bin\sonar-scanner.bat"))) {
        throw "sonar-scanner.bat not found under $scannerHome"
    }
    Write-Host "Installed SonarScanner to $scannerHome"
}
$envFile = Join-Path $repoRoot ".env.sonar"
$lines = @()
if (Test-Path $envFile) {
    $lines = Get-Content $envFile | Where-Object { $_ -notmatch '^\s*SONAR_SCANNER_HOME=' }
}
$lines += "SONAR_SCANNER_HOME=$scannerHome"
Set-Content -Path $envFile -Value ($lines -join "`n") -Encoding UTF8
Write-Host "Updated SONAR_SCANNER_HOME in .env.sonar"
Write-Host "Run: .\scripts\sonar\run-scan.ps1"
