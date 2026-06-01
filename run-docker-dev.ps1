#Requires -Version 5.1
<#
.SYNOPSIS
  Start the SmartD / RAG Studio stack in Docker for local dev (Windows handoff).

.DESCRIPTION
  - Merges env/compose.defaults.env into .env via scripts/sync_env.py
  - model-server-bge downloads weights once into .data/model-server-bge-hf/ (survives recreate)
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

$Root = $PSScriptRoot
if (-not $Root) { $Root = (Get-Location).Path }
Set-Location $Root

$ComposeArgs = @(
    "-f", "docker-compose.yml",
    "-f", "docker-compose.raas.yml",
    "-f", "docker-compose.dev.yml"
)

function Get-DefaultStackModels {
    $stacksPath = Join-Path $Root "models\search_stacks.json"
    if (-not (Test-Path $stacksPath)) {
        throw "Missing models/search_stacks.json — cannot resolve default embed/rerank ids"
    }
    $doc = Get-Content $stacksPath -Raw | ConvertFrom-Json
    $defaultId = [string]$doc.default_stack_id
    $stack = @($doc.stacks | Where-Object { $_.id -eq $defaultId } | Select-Object -First 1)
    if (-not $stack) {
        throw "Default stack '$defaultId' not found in models/search_stacks.json"
    }
    return [string]$stack.embedding_model, [string]$stack.reranker_model
}

function Get-SafeModelDirName {
    param([string]$ModelId)
    $cleaned = ($ModelId.Trim() -replace '[^a-zA-Z0-9._-]+', '-').Trim('-')
    if (-not $cleaned) { return "model" }
    return $cleaned
}

function Test-DockerAvailable {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw "Docker is not installed or not on PATH. Install Docker Desktop for Windows."
    }
    $null = docker compose version 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "docker compose is not available. Update Docker Desktop."
    }
    docker info 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Docker daemon is not running. Start Docker Desktop and try again."
    }
}

function Test-ModelsInstalled {
    $embeddingModel, $rerankerModel = Get-DefaultStackModels
    $modelsRoot = Join-Path $Root "models\local"
    $embDir = Join-Path $modelsRoot (Get-SafeModelDirName $embeddingModel)
    $rerDir = Join-Path $modelsRoot (Get-SafeModelDirName $rerankerModel)
    return (Test-Path $embDir) -and (Test-Path $rerDir)
}

function Import-EnvLocalFile {
    $localPath = Join-Path $Root ".env.local"
    if (-not (Test-Path $localPath)) { return }
    Get-Content $localPath | ForEach-Object {
        $line = $_.Trim()
        if (-not $line -or $line.StartsWith("#")) { return }
        $idx = $line.IndexOf("=")
        if ($idx -lt 1) { return }
        $key = $line.Substring(0, $idx).Trim()
        $val = $line.Substring($idx + 1).Trim()
        Set-Item -Path "env:$key" -Value $val
    }
}

function Invoke-DevPreflight {
    Write-Host "Resolving dev stack ports and URLs..."
    python (Join-Path $Root "scripts\dev_stack_preflight.py") --for-compose-up
    if ($LASTEXITCODE -ne 0) { throw "dev_stack_preflight failed" }
    Import-EnvLocalFile
}

function Ensure-DevEnv {
    Write-Host "Syncing compose defaults into .env..."
    python (Join-Path $Root "scripts\sync_env.py") --profile dev --create --merge-missing
    if ($LASTEXITCODE -ne 0) { throw "sync_env failed" }
    python (Join-Path $Root "scripts\sync_env.py") --profile dev --check
    if ($LASTEXITCODE -ne 0) { throw "sync_env check failed — .env missing required keys" }
}

function Ensure-Models {
    $cacheDir = Join-Path $Root ".data\model-server-bge-hf"
    if (Test-Path $cacheDir) {
        $hasHub = @(Get-ChildItem -Path $cacheDir -Recurse -Directory -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -eq 'hub' }).Count -gt 0
        if ($hasHub) {
            Write-Host "Model-server HF cache present at .data/model-server-bge-hf (recreate will not re-download)."
            return
        }
    }
    Write-Host "First model-server start will download weights into .data/model-server-bge-hf (one-time; large download)."
}

function Wait-HttpUrl {
    param([string]$Url, [string]$Label)
    $elapsed = 0
    while ($elapsed -lt $TimeoutSec) {
        try {
            Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 5 | Out-Null
            Write-Host "OK $Label"
            return
        } catch {
            Start-Sleep -Seconds 5
            $elapsed += 5
            if ($elapsed % 30 -eq 0) {
                Write-Host "  still waiting for $Label ($elapsed s)..."
            }
        }
    }
    throw "Timeout waiting for $Label at $Url"
}

function Wait-ApiHealth {
    Write-Host "Waiting for API health..."
    $elapsed = 0
    while ($elapsed -lt $TimeoutSec) {
        docker compose @ComposeArgs exec -T api curl -fsS http://127.0.0.1:8000/api/health 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) {
            Write-Host "OK API"
            return
        }
        Start-Sleep -Seconds 5
        $elapsed += 5
        if ($elapsed % 30 -eq 0) {
            Write-Host "  still waiting for API ($elapsed s)..."
        }
    }
    throw "Timeout waiting for API health"
}

function Wait-StackHealthy {
    Wait-ApiHealth
    $mcpHealth = if ($env:SMARTD_PUBLIC_MCP_URL) {
        $u = $env:SMARTD_PUBLIC_MCP_URL.TrimEnd("/")
        if ($u.EndsWith("/mcp")) { $u.Substring(0, $u.Length - 4) + "/health" } else { "$u/health" }
    } else {
        $mcpPort = if ($env:MCP_HOST_PORT) { $env:MCP_HOST_PORT } else { "8081" }
        "http://127.0.0.1:${mcpPort}/health"
    }
    Wait-HttpUrl -Url $mcpHealth -Label "MCP gateway"
    $chromaPort = if ($env:CHROMA_HOST_PORT) { $env:CHROMA_HOST_PORT } else { "8100" }
    try {
        Wait-HttpUrl -Url "http://127.0.0.1:${chromaPort}/api/v2/heartbeat" -Label "Chroma"
    } catch {
        Write-Host "  (Chroma heartbeat not reachable on host :$chromaPort - OK if only used in-container)"
    }
}

function Invoke-ComposeTeardown {
    param([switch]$WithVolumes)
    $downArgs = @("down", "--remove-orphans")
    if ($WithVolumes) { $downArgs += "-v" }
    docker compose @ComposeArgs @downArgs
}

function Show-Success {
    $uiUrl = if ($env:SMARTD_PUBLIC_UI_URL) { $env:SMARTD_PUBLIC_UI_URL } else {
        $p = if ($env:SMARTD_HTTP_PORT) { $env:SMARTD_HTTP_PORT } else { "8080" }
        "http://localhost:$p"
    }
    Write-Host ""
    Write-Host "Stack is ready (RaaS / prod-like Chroma HTTP)."
    $py = @"
import sys
sys.path.insert(0, r'$Root\src')
from local_rag.runtime.public_urls import format_stack_summary_lines
for line in format_stack_summary_lines():
    print(line)
"@
    python -c $py
    Write-Host ""
    Write-Host "Live reload: edit src/, api/, models/, config/ — no restart needed."
    Write-Host "Reset Chroma volume:  .\scripts\chroma-reset.ps1"
    Write-Host "Stop:                 .\run-docker-dev.ps1 -Stop"
    Write-Host "Full down+up:         .\run-docker-dev.ps1 -Fresh"
    if (-not $NoBrowser) {
        Start-Process $uiUrl
    }
}

function Warn-LowMemory {
    try {
        $cs = Get-CimInstance Win32_ComputerSystem -ErrorAction Stop
        $gb = [math]::Round($cs.TotalPhysicalMemory / 1GB, 1)
        if ($gb -lt 24) {
            Write-Host "Warning: system RAM is about ${gb} GB. RaaS stack needs Chroma + model-server + API; close other apps if startup fails."
        }
    } catch {
        # optional
    }
}

if ($Stop) {
    Invoke-ComposeTeardown
    Write-Host "Stack stopped."
    exit 0
}
if ($Clean) {
    $confirm = Read-Host "Remove containers and ALL named volumes (Chroma, postgres)? Model weights in .data/ are kept unless you delete that folder. [y/N]"
    if ($confirm -match '^[yY]') {
        Invoke-ComposeTeardown -WithVolumes
        Write-Host "Stack stopped and volumes removed."
    } else {
        Write-Host "Cancelled."
    }
    exit 0
}

Test-DockerAvailable
Warn-LowMemory
Ensure-DevEnv
Invoke-DevPreflight
Ensure-Models

Write-Host "Starting RaaS Docker stack (Chroma HTTP + model-server)..."

$composeEnv = @()
if (Test-Path (Join-Path $Root ".env")) { $composeEnv += "--env-file", ".env" }
if (Test-Path (Join-Path $Root ".env.local")) { $composeEnv += "--env-file", ".env.local" }

$imageId = docker images -q smartd-api-cpu:local 2>$null
if (-not $imageId) { $imageId = docker images -q smartd-api:local }
$imageMissing = [string]::IsNullOrWhiteSpace($imageId)
if ($Build -or $imageMissing) {
    Write-Host "Building images - first run may take 15-25 minutes."
    docker compose @ComposeArgs build api ingest-worker
    if ($LASTEXITCODE -ne 0) { throw "docker compose build failed" }
}

if ($Fresh) {
    Write-Host "Stopping stack before start (-Fresh)..."
    Invoke-ComposeTeardown
}
if ($Recreate -or $Fresh) {
    Write-Host "Recreating containers (host bind-mounts for projects/logs; keeping Chroma volume)..."
    docker compose @ComposeArgs @composeEnv up -d --build --force-recreate --wait --wait-timeout $TimeoutSec
} else {
    docker compose @ComposeArgs @composeEnv up -d --wait --wait-timeout $TimeoutSec
}
if ($LASTEXITCODE -ne 0) {
    Write-Host "compose --wait failed or timed out; checking health manually..."
    Wait-StackHealthy
}
Show-Success
