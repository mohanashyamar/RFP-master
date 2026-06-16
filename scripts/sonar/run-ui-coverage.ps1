# Generate ui/coverage/lcov.info for SonarQube JS/TS coverage import.
param(
    [switch]$StrictTests
)
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\_sonar-env.ps1"
$repoRoot = Get-SonarRepoRoot
$uiRoot = Join-Path $repoRoot "ui"
$coverageDir = Join-Path $uiRoot "coverage"
$lcovPath = Join-Path $coverageDir "lcov.info"
if (-not (Test-Path $uiRoot)) {
    throw "UI directory not found: $uiRoot"
}
$testFiles = Get-ChildItem -Path (Join-Path $uiRoot "src") -Recurse -Filter "*.test.mjs" -ErrorAction SilentlyContinue
if (-not $testFiles -or $testFiles.Count -eq 0) {
    Write-Warning "No ui/src/**/*.test.mjs files found. Skipping UI coverage (Sonar scan will omit JS coverage)."
    exit 0
}
if (Test-Path $coverageDir) {
    Remove-Item -Recurse -Force $coverageDir
}
New-Item -ItemType Directory -Path $coverageDir -Force | Out-Null
Push-Location $uiRoot
try {
    $node = Get-Command node -ErrorAction SilentlyContinue
    if (-not $node) { throw "node not found on PATH" }
    Write-Host "Running Node test coverage on $($testFiles.Count) file(s)..."
    $nodeArgs = @(
        "--experimental-test-coverage",
        "--test",
        "--test-reporter=lcov",
        "--test-reporter-destination=$lcovPath"
    )
    foreach ($file in $testFiles) { $nodeArgs += $file.FullName }
    & $node.Source @nodeArgs
    $testExit = $LASTEXITCODE
    if ($testExit -ne 0) {
        if ($StrictTests) {
            throw "UI tests exited with code $testExit"
        }
        Write-Warning "UI tests exited with code $testExit"
    }
    if (-not (Test-Path $lcovPath)) {
        Write-Warning "lcov.info was not generated at $lcovPath"
        exit 0
    }
    $sizeKb = [math]::Round((Get-Item $lcovPath).Length / 1KB, 1)
    Write-Host "Wrote ui/coverage/lcov.info ($sizeKb KB) for sonar.javascript.lcov.reportPaths"
} finally {
    Pop-Location
}
exit 0
