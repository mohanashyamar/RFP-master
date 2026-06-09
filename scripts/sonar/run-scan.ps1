# Run sonar-scanner against local SonarQube CE (native CLI preferred; Docker optional).
param(
    [switch]$UseDocker,
    [switch]$SkipTests,
    [switch]$StrictTests,
    [string]$SonarHostUrl,
    [string]$ProjectKey,
    [string]$Token
)
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\_sonar-env.ps1"
$env = Import-SonarEnv
if ($SonarHostUrl) { $env["SONAR_HOST_URL"] = $SonarHostUrl }
if ($ProjectKey) { $env["SONAR_PROJECT_KEY"] = $ProjectKey }
if ($Token) { $env["SONAR_TOKEN"] = $Token }
if (-not $env["SONAR_TOKEN"]) {
    throw "SONAR_TOKEN missing. Run scripts/sonar/bootstrap-local.ps1 first."
}
$repoRoot = Get-SonarRepoRoot
$scannerWork = Join-Path $repoRoot ".scannerwork"
if (Test-Path $scannerWork) {
    Remove-Item -Recurse -Force $scannerWork
    Write-Host "Cleared stale .scannerwork cache."
}
Push-Location $repoRoot
try {
    $dirty = @(git status --porcelain --untracked-files=no 2>$null)
    $untracked = @(git ls-files --others --exclude-standard -- api src ui/src tests 2>$null)
    if ($dirty.Count -gt 0 -or $untracked.Count -gt 0) {
        Write-Warning @"
Uncommitted or untracked source files detected ($($dirty.Count) modified, $($untracked.Count) untracked under api/src/ui/tests).
SonarQube may report 'Missing blame information' and new-code metrics can be inaccurate until changes are committed.
"@
    }
} finally {
    Pop-Location
}
if (-not (Wait-SonarQubeUp -SonarHostUrl $env["SONAR_HOST_URL"] -TimeoutSeconds 10)) {
    throw "SonarQube is not running. Run scripts/sonar/start-local.ps1 first."
}
if (-not $SkipTests) {
    $coverageArgs = @()
    if ($StrictTests) { $coverageArgs += "-StrictTests" }
    & "$PSScriptRoot\run-coverage.ps1" @coverageArgs
} else {
    Write-Warning "Skipping pytest coverage (-SkipTests). SonarQube coverage metrics will be stale or empty."
}
if ($UseDocker) {
    Write-Warning "Avoid running Docker and native scans in parallel; a long Docker run can upload an older analysis timestamp and fail validation."
    $dockerHostUrl = $env["SONAR_HOST_URL"]
    if ($dockerHostUrl -match 'localhost|127\.0\.0\.1') {
        $dockerHostUrl = $dockerHostUrl -replace 'localhost', 'host.docker.internal' -replace '127\.0\.0\.1', 'host.docker.internal'
    }
    Write-Host "Running scan via Docker sonar-scanner-cli ($dockerHostUrl)..."
    docker run --rm `
        -e "SONAR_HOST_URL=$dockerHostUrl" `
        -e "SONAR_TOKEN=$($env['SONAR_TOKEN'])" `
        -v "${repoRoot}:/usr/src" `
        sonarsource/sonar-scanner-cli:latest
    if ($LASTEXITCODE -ne 0) { throw "sonar-scanner-cli exited with code $LASTEXITCODE" }
} else {
    $scanner = Resolve-SonarScannerExe -Env $env
    if (-not $scanner) {
        throw @"
sonar-scanner not found.

Install one of:
  1. Download CLI zip: https://docs.sonarsource.com/sonarqube-community-build/analyzing-source-code/scanners/sonarscanner/
     Extract to .tools/sonar-scanner and set SONAR_SCANNER_HOME in .env.sonar
  2. Re-run with -UseDocker (uses sonarsource/sonar-scanner-cli, not the CE server image)
"@
    }
    Write-Host "Running scan via $scanner ..."
    Push-Location $repoRoot
    try {
        $proc = Start-Process -FilePath $scanner `
            -ArgumentList @(
                "-Dsonar.host.url=$($env['SONAR_HOST_URL'])",
                "-Dsonar.token=$($env['SONAR_TOKEN'])",
                "-Dsonar.projectKey=$($env['SONAR_PROJECT_KEY'])"
            ) `
            -NoNewWindow -Wait -PassThru
        if ($proc.ExitCode -ne 0) { throw "sonar-scanner exited with code $($proc.ExitCode)" }
    } finally {
        Pop-Location
    }
}
Write-Host "Scan finished. Dashboard: $($env['SONAR_HOST_URL'])/dashboard?id=$($env['SONAR_PROJECT_KEY'])"
