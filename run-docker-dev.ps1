#Requires -Version 5.1
<#
.SYNOPSIS
  Start the SmartD / RAG Studio stack in Docker for local dev (Windows handoff).

.DESCRIPTION
  - Merges env/compose.defaults.env into .env via scripts/sync_env.py
  - model-server downloads weights once into .data/model-server-hf/ (dev bind-mount; survives recreate)
  - Starts RaaS stack (Chroma HTTP + model-server + API + ingest-worker) - prod-like
  - Waits for health and opens the UI in your browser

.EXAMPLE
  .\run-docker-dev.ps1

.EXAMPLE
  .\run-docker-dev.ps1 -Stop

.EXAMPLE
  .\run-docker-dev.ps1 -Clean
#>
param(
    [switch]$NoBrowser,
    [int]$TimeoutSec = 1200,
    [switch]$Stop,
    [switch]$Clean,
    [switch]$Build,
    [switch]$Recreate,
    [switch]$Fresh
)

$ErrorActionPreference = "Stop"

$SmartdRoot = $PSScriptRoot
if (-not $SmartdRoot) { $SmartdRoot = (Get-Location).Path }
Set-Location $SmartdRoot

$SmartdTimeoutSec = $TimeoutSec
$SmartdNoBrowser = $NoBrowser
. (Join-Path $SmartdRoot "scripts\docker\compose-stack-common.ps1")
$SmartdComposeArgs = Get-SmartdDevComposeFileArgs

function Get-DefaultCatalogModels {
    $catalogPath = Join-Path $SmartdRoot "alembic\seeds\catalog.json"
    if (-not (Test-Path $catalogPath)) {
        throw "Missing alembic/seeds/catalog.json — cannot resolve default embed/rerank ids"
    }
    $doc = Get-Content $catalogPath -Raw | ConvertFrom-Json
    $embed = @($doc.models | Where-Object { $_.role -eq 'embedding' } | Select-Object -First 1)
    $rerank = @($doc.models | Where-Object { $_.role -eq 'rerank' } | Select-Object -First 1)
    if (-not $embed -or -not $rerank) {
        throw "catalog.json must include at least one embedding and one rerank model"
    }
    return [string]$embed.id, [string]$rerank.id
}

function Get-SafeModelDirName {
    param([string]$ModelId)
    $cleaned = ($ModelId.Trim() -replace '[^a-zA-Z0-9._-]+', '-').Trim('-')
    if (-not $cleaned) { return "model" }
    return $cleaned
}

function Test-ModelsInstalled {
    $embeddingModel, $rerankerModel = Get-DefaultCatalogModels
    $modelsRoot = Join-Path $SmartdRoot "models\local"
    $embDir = Join-Path $modelsRoot (Get-SafeModelDirName $embeddingModel)
    $rerDir = Join-Path $modelsRoot (Get-SafeModelDirName $rerankerModel)
    return (Test-Path $embDir) -and (Test-Path $rerDir)
}

if ($Stop) {
    Invoke-SmartdComposeTeardown
    Write-Host "Stack stopped."
    exit 0
}
if ($Clean) {
    $confirm = Read-Host "Remove containers and ALL named volumes (Chroma, postgres)? Model weights in .data/ are kept unless you delete that folder. [y/N]"
    if ($confirm -match '^[yY]') {
        Invoke-SmartdComposeTeardown -WithVolumes
        Write-Host "Stack stopped and volumes removed."
    } else {
        Write-Host "Cancelled."
    }
    exit 0
}

Test-SmartdDockerAvailable
Warn-SmartdLowMemory
Invoke-SmartdDevEnvSync
Invoke-SmartdDevPreflight
Show-SmartdModelCacheHint

Write-Host "Starting RaaS Docker stack (Chroma HTTP + model-server)..."

$composeEnv = Get-SmartdComposeEnvFileArgs
$imageMissing = Test-SmartdApiImageMissing
$didBuild = $false
if ($Build -or $imageMissing) {
    Write-Host "For prod UI or Jina images, run: .\scripts\docker\build-all.ps1 [-IncludeJina]"
    Invoke-SmartdDevImageBuild
    $didBuild = $true
}

if ($Fresh) {
    Write-Host "Stopping stack before start (-Fresh)..."
    Invoke-SmartdComposeTeardown
}
$useBuildOnUp = $Recreate -or $Fresh -or $didBuild -or $imageMissing
if ($useBuildOnUp) {
    if ($Recreate -or $Fresh) {
        Write-Host "Recreating containers (host bind-mounts for projects/logs; keeping Chroma volume)..."
        $upArgs = @("up", "-d", "--build", "--force-recreate", "--wait", "--wait-timeout", $TimeoutSec)
    } else {
        Write-Host "Starting containers (with image build if needed)..."
        $upArgs = @("up", "-d", "--build", "--wait", "--wait-timeout", $TimeoutSec)
    }
    docker compose @SmartdComposeArgs @composeEnv @upArgs
} else {
    docker compose @SmartdComposeArgs @composeEnv up -d --wait --wait-timeout $TimeoutSec
}
if ($LASTEXITCODE -ne 0) {
    Write-Host "compose --wait failed or timed out; checking health manually..."
    Wait-SmartdStackHealthy
}
Show-SmartdStackSuccess
