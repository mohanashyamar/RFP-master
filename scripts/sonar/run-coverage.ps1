# Generate SonarQube coverage and test-execution reports (Python Cobertura/JUnit + UI lcov by default).
param(
    [switch]$StrictTests,
    [switch]$SkipUi,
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
    foreach ($moduleSpec in @(
            @{ Import = "pytest_cov"; Package = "pytest-cov==6.0.0" },
            @{ Import = "psycopg_pool"; Package = "psycopg[binary,pool]>=3.2" },
            @{ Import = "pytest_timeout"; Package = "pytest-timeout>=2.3.0" }
        )) {
        $importCheck = & $python -c "import $($moduleSpec.Import)" 2>$null
        if ($LASTEXITCODE -ne 0) {
            Write-Host "Installing $($moduleSpec.Package) into .venv..."
            uv pip install --python $python $moduleSpec.Package | Out-Null
        }
    }
    foreach ($artifact in @($coverageXml, $junitXml, (Join-Path $repoRoot ".coverage"))) {
        if (Test-Path $artifact) {
            Remove-Item -Force $artifact
        }
    }
    # Block docker-compose hostnames from .env (load_dotenv uses override=False).
    # Without this, API TestClient startup can load DATABASE_URL=...@postgres:5432 and hang for hours.
    foreach ($key in @("DATABASE_URL", "REDIS_URL", "CHROMA_HOST")) {
        Set-Item -Path "Env:$key" -Value ""
    }
    Set-Item -Path "Env:PROJECT_STORE" -Value "yaml"
    Write-Host "Running pytest with Cobertura (coverage.xml) and JUnit (pytest-report.xml) for SonarQube..."
    $pytestCmd = @(
        "-m", "pytest", "tests",
        "-o", "addopts=",
        "--continue-on-collection-errors",
        "--timeout=120",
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
    if (-not (Test-Path $junitXml)) {
        throw "pytest-report.xml was not generated. SonarQube cannot import xUnit results without it."
    }
    $junitKb = [math]::Round((Get-Item $junitXml).Length / 1KB, 1)
    Write-Host "Wrote pytest-report.xml ($junitKb KB) for sonar.python.xunit.reportPath"
    if ($pytestExit -ne 0) {
        $msg = "pytest exited with code $pytestExit"
        if ($StrictTests) {
            throw $msg
        }
        Write-Warning "$msg - coverage reports were still generated (SonarCloud-style partial import)."
    }
    if (-not $SkipUi) {
        $uiParams = @{}
        if ($StrictTests) { $uiParams["StrictTests"] = $true }
        & "$PSScriptRoot\run-ui-coverage.ps1" @uiParams
    }
} finally {
    Pop-Location
}
exit 0
