# Generate SonarQube coverage and test-execution reports (Cobertura + JUnit), matching SonarCloud CI flow.
param(
    [switch]$StrictTests,
    [string[]]$ExtraPytestArgs
)
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\_sonar-env.ps1"
$repoRoot = Get-SonarRepoRoot
$coverageXml = Join-Path $repoRoot "coverage.xml"
$junitXml = Join-Path $repoRoot "pytest-report.xml"
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
Push-Location $repoRoot
try {
    if (-not (Test-Path $python)) {
        Write-Host "Bootstrapping .venv (uv sync --frozen --group dev)..."
        uv sync --frozen --group dev
        if (-not (Test-Path $python)) {
            throw ".venv not found after uv sync. Install dependencies before running coverage."
        }
    }
    $covCheck = & $python -c "import pytest_cov" 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Installing pytest-cov into .venv..."
        uv pip install --python $python "pytest-cov==6.0.0" | Out-Null
    }
    foreach ($artifact in @($coverageXml, $junitXml, (Join-Path $repoRoot ".coverage"))) {
        if (Test-Path $artifact) {
            Remove-Item -Force $artifact
        }
    }
    Write-Host "Running pytest with Cobertura (coverage.xml) and JUnit (pytest-report.xml) for SonarQube..."
    $pytestCmd = @(
        "-m", "pytest", "tests",
        "--continue-on-collection-errors",
        "--cov=.",
        "--cov-report=xml:$coverageXml",
        "--junitxml=$junitXml",
        "-q"
    )
    if ($ExtraPytestArgs) {
        $pytestCmd += $ExtraPytestArgs
    }
    & $python @pytestCmd
    $pytestExit = $LASTEXITCODE
    if (-not (Test-Path $coverageXml)) {
        throw "coverage.xml was not generated. SonarQube cannot import Python coverage without it."
    }
    $sizeKb = [math]::Round((Get-Item $coverageXml).Length / 1KB, 1)
    Write-Host "Wrote coverage.xml ($sizeKb KB) for sonar.python.coverage.reportPaths"
    if (Test-Path $junitXml) {
        Write-Host "Wrote pytest-report.xml for sonar.python.xunit.reportPath"
    }
    if ($pytestExit -ne 0) {
        $msg = "pytest exited with code $pytestExit"
        if ($StrictTests) {
            throw $msg
        }
        Write-Warning "$msg - coverage reports were still generated (SonarCloud-style partial import)."
    }
} finally {
    Pop-Location
}
exit 0
