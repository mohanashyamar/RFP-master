# Full-stack SonarQube sync: Python + UI coverage, scanner upload, wait for CE, print summary.
# One command updates the dashboard — no separate UI step unless you pass -SkipUi.
param(
    [switch]$UseDocker,
    [switch]$SkipTests,
    [switch]$StrictTests,
    [switch]$SkipUi,
    [switch]$SkipWait,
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
    try {
        Remove-Item -Recurse -Force $scannerWork -ErrorAction Stop
        Write-Host "Cleared stale .scannerwork cache."
    } catch {
        Write-Warning "Could not clear .scannerwork (another scanner or SonarLint may hold a lock). Continuing."
    }
}
Push-Location $repoRoot
try {
    $dirty = @(Invoke-GitLines status --porcelain --untracked-files=no)
    $untracked = @(Invoke-GitLines ls-files --others --exclude-standard -- api src ui/src tests)
    if ($dirty.Count -gt 0 -or $untracked.Count -gt 0) {
        Write-Warning @"
Uncommitted or untracked source files detected ($($dirty.Count) modified, $($untracked.Count) untracked under api/src/ui/tests).
SonarQube may report 'Missing blame information' and new-code metrics can be inaccurate until changes are committed.
"@
    }
} finally {
    Pop-Location
}
$lcovPath = Join-Path $repoRoot "ui\coverage\lcov.info"
Push-Location $repoRoot
try {
    if (-not $SkipUi -and -not (Test-Path $lcovPath)) {
        Write-Host "UI lcov will be generated during this run (full-stack default)."
    }
} finally {
    Pop-Location
}
if (-not (Wait-SonarQubeUp -SonarHostUrl $env["SONAR_HOST_URL"] -TimeoutSeconds 10)) {
    throw "SonarQube is not running. Run scripts/sonar/start-local.ps1 first."
}
$coverageXml = Join-Path $repoRoot "coverage.xml"
$junitXml = Join-Path $repoRoot "pytest-report.xml"
if (-not $SkipTests) {
    $coverageParams = @{}
    if ($StrictTests) { $coverageParams["StrictTests"] = $true }
    if ($SkipUi) { $coverageParams["SkipUi"] = $true }
    Write-Host "Running full-stack coverage (Python + UI unless -SkipUi)..."
    & "$PSScriptRoot\run-coverage.ps1" @coverageParams
    if (-not (Test-Path $coverageXml)) {
        throw "coverage.xml missing after run-coverage.ps1. SonarQube cannot import Python coverage."
    }
    if (-not (Test-Path $junitXml)) {
        throw "pytest-report.xml missing after run-coverage.ps1. SonarQube cannot import xUnit test results."
    }
} else {
    Write-Warning "Skipping pytest coverage (-SkipTests). Coverage and xUnit reports will not be imported."
    foreach ($staleReport in @(
            (Join-Path $repoRoot "coverage.xml"),
            (Join-Path $repoRoot "pytest-report.xml"),
            (Join-Path $repoRoot ".coverage")
        )) {
        if (Test-Path $staleReport) {
            Remove-Item -Force $staleReport
            Write-Host "Removed stale report: $staleReport"
        }
    }
}
if ($UseDocker) {
    Write-Warning "Avoid running Docker and native scans in parallel; a long Docker run can upload an older analysis timestamp and fail validation."
    $dockerHostUrl = $env["SONAR_HOST_URL"]
    if ($dockerHostUrl -match 'localhost|127\.0\.0\.1') {
        $dockerHostUrl = $dockerHostUrl -replace 'localhost', 'host.docker.internal' -replace '127\.0\.0\.1', 'host.docker.internal'
    }
    Write-Host "Running scan via Docker sonar-scanner-cli ($dockerHostUrl)..."
    $dockerEnv = @(
        "-e", "SONAR_HOST_URL=$dockerHostUrl",
        "-e", "SONAR_TOKEN=$($env['SONAR_TOKEN'])"
    )
    if ($SkipTests) {
        $dockerEnv += @(
            "-e", "SONAR_PYTHON_COVERAGE_REPORTPATHS=",
            "-e", "SONAR_PYTHON_XUNIT_REPORTPATH="
        )
    }
    docker run --rm @dockerEnv `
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
        $scannerArgs = @(
            "-Dsonar.host.url=$($env['SONAR_HOST_URL'])",
            "-Dsonar.token=$($env['SONAR_TOKEN'])",
            "-Dsonar.projectKey=$($env['SONAR_PROJECT_KEY'])"
        )
        if ($SkipTests) {
            # Avoid importing stale Cobertura/xUnit artifacts when pytest did not run.
            $scannerArgs += @(
                "-Dsonar.python.coverage.reportPaths=",
                "-Dsonar.python.xunit.reportPath="
            )
        }
        $proc = Start-Process -FilePath $scanner `
            -ArgumentList $scannerArgs `
            -NoNewWindow -Wait -PassThru
        if ($proc.ExitCode -ne 0) { throw "sonar-scanner exited with code $($proc.ExitCode)" }
    } finally {
        Pop-Location
    }
}
if (-not $SkipWait) {
    Wait-SonarAnalysisComplete -Env $env | Out-Null
}
Write-SonarDashboardSummary -Env $env
