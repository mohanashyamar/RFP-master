#Requires -Version 5.1
<#
.SYNOPSIS
  Start the SmartD / RAG Studio stack in Docker for local dev (Windows handoff).

.DESCRIPTION
  - Creates .env from .env.docker.dev.example when missing
  - Downloads embedding/reranker models into models/local on first run
  - Starts colocated API+MCP by default (lower RAM); use -Split for separate services
  - Waits for health and opens the UI in your browser

.EXAMPLE
  .\run-docker-dev.ps1

.EXAMPLE
  .\run-docker-dev.ps1 -Stop

.EXAMPLE
  .\run-docker-dev.ps1 -Clean
#>
param(
    [switch]$Split,
    [switch]$NoBrowser,
    [int]$TimeoutSec = 300,
    [switch]$Stop,
    [switch]$Clean
)

$ErrorActionPreference = "Stop"

$Root = $PSScriptRoot
if (-not $Root) { $Root = (Get-Location).Path }
Set-Location $Root

$ComposeBase = @("-f", "docker-compose.yml")
$ComposeColocated = @("-f", "docker-compose.yml", "-f", "docker-compose.colocated.yml")
$ProfileMarker = Join-Path $Root ".docker-dev-profile"

$EmbeddingModel = "BAAI/bge-small-en-v1.5"
$RerankerModel = "BAAI/bge-reranker-base"

function Get-SafeModelDirName {
    param([string]$ModelId)
    $cleaned = ($ModelId.Trim() -replace '[^a-zA-Z0-9._-]+', '-').Trim('-')
    if (-not $cleaned) { return "model" }
    return $cleaned
}

function Get-ComposeArgs {
    if ($Split) { return $ComposeBase }
    return $ComposeColocated
}

function Get-ApiServiceName {
    if ($Split) { return "api" }
    return "worker"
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
    $modelsRoot = Join-Path $Root "models\local"
    $embDir = Join-Path $modelsRoot (Get-SafeModelDirName $EmbeddingModel)
    $rerDir = Join-Path $modelsRoot (Get-SafeModelDirName $RerankerModel)
    return (Test-Path $embDir) -and (Test-Path $rerDir)
}

function Ensure-DevEnv {
    $envPath = Join-Path $Root ".env"
    $template = Join-Path $Root ".env.docker.dev.example"
    if (-not (Test-Path $envPath)) {
        if (-not (Test-Path $template)) {
            throw "Missing $template — cannot create .env"
        }
        Copy-Item $template $envPath
        Write-Host "Created .env from .env.docker.dev.example"
        return
    }
    $content = Get-Content $envPath -Raw
    if ($content -notmatch '(?m)^\s*LOCAL_RAG_DEV_MODE\s*=\s*1\s*$') {
        Write-Host "Note: .env exists but LOCAL_RAG_DEV_MODE may not be 1. Dev /docs need LOCAL_RAG_DEV_MODE=1."
    }
}

function Ensure-Models {
    if (Test-ModelsInstalled) { return }
    Write-Host "First run: downloading models into models/local (requires internet, ~1-2 GB)..."
    $modelsDir = Join-Path $Root "models\local"
    New-Item -ItemType Directory -Force -Path $modelsDir | Out-Null
    $modelsAbs = (Resolve-Path $modelsDir).Path
    Write-Host "Building api image for model download..."
    docker compose @ComposeBase build api
    if ($LASTEXITCODE -ne 0) { throw "docker compose build api failed" }
    $py = "from local_rag.models.startup import ensure_local_models; ensure_local_models({}, embedding_model='$EmbeddingModel', reranker_model='$RerankerModel')"
    docker compose @ComposeBase run --rm --no-deps `
        -v "${modelsAbs}:/app/models/local:rw" `
        -e HF_OFFLINE=false `
        -e SMARTD_AUTO_DOWNLOAD_MODELS=1 `
        -e SMARTD_REQUIRE_LOCAL_MODELS=0 `
        -e EMBEDDING_MODEL=$EmbeddingModel `
        -e RERANKER_MODEL=$RerankerModel `
        api python -c "$py"
    if ($LASTEXITCODE -ne 0) {
        throw "Model download failed. See models/local/README.md or check network/proxy settings."
    }
    if (-not (Test-ModelsInstalled)) {
        throw "Models still missing under models/local after download."
    }
    Write-Host "Models ready."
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
    param([string[]]$ComposeArgs, [string]$ServiceName)
    Write-Host "Waiting for API health (service: $ServiceName)..."
    $elapsed = 0
    while ($elapsed -lt $TimeoutSec) {
        docker compose @ComposeArgs exec -T $ServiceName curl -fsS http://127.0.0.1:8000/api/health 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) {
            Write-Host "OK API ($ServiceName)"
            return
        }
        Start-Sleep -Seconds 5
        $elapsed += 5
        if ($elapsed % 30 -eq 0) {
            Write-Host "  still waiting for API ($elapsed s)..."
        }
    }
    throw "Timeout waiting for API health in container '$ServiceName'"
}

function Wait-StackHealthy {
    param([string[]]$ComposeArgs)
    $svc = Get-ApiServiceName
    Wait-ApiHealth -ComposeArgs $ComposeArgs -ServiceName $svc
    $mcpPort = if ($env:MCP_HOST_PORT) { $env:MCP_HOST_PORT } else { "8081" }
    Wait-HttpUrl -Url "http://127.0.0.1:${mcpPort}/health" -Label "MCP gateway"
}

function Invoke-ComposeDown {
    param([switch]$WithVolumes)
    if ($WithVolumes) {
        docker compose @ComposeColocated down -v
    } else {
        docker compose @ComposeColocated down
    }
    if ($LASTEXITCODE -ne 0) { throw "docker compose down failed" }
    if (Test-Path $ProfileMarker) { Remove-Item $ProfileMarker -Force }
}

function Show-Success {
    param([string[]]$ComposeArgs)
    $uiPort = if ($env:SMARTD_HTTP_PORT) { $env:SMARTD_HTTP_PORT } else { "8080" }
    $mcpPort = if ($env:MCP_HOST_PORT) { $env:MCP_HOST_PORT } else { "8081" }
    $uiUrl = "http://localhost:${uiPort}"
    $docsUrl = "${uiUrl}/api/docs"
    $mcpUrl = "http://localhost:${mcpPort}/mcp"
    $composeFiles = $ComposeArgs -join " "
    Write-Host ""
    Write-Host "Stack is ready (dev mode)."
    Write-Host "  RAG Studio:  $uiUrl"
    Write-Host "  API docs:    $docsUrl"
    Write-Host "  MCP:         $mcpUrl"
    Write-Host ""
    Write-Host "Stop:  .\run-docker-dev.ps1 -Stop"
    Write-Host "       docker $composeFiles down"
    if (-not $NoBrowser) {
        Start-Process $uiUrl
    }
}

function Warn-LowMemory {
    if ($Split) { return }
    try {
        $cs = Get-CimInstance Win32_ComputerSystem -ErrorAction Stop
        $gb = [math]::Round($cs.TotalPhysicalMemory / 1GB, 1)
        if ($gb -lt 16) {
            Write-Host "Warning: system RAM is about ${gb} GB. Colocated stack targets ~12 GB; close other apps if startup fails."
        }
    } catch {
        # optional check
    }
}

# --- Stop / Clean ---
if ($Stop) {
    Invoke-ComposeDown
    Write-Host "Stack stopped."
    exit 0
}
if ($Clean) {
    $confirm = Read-Host "Remove containers and named volumes (org data, vector DB)? [y/N]"
    if ($confirm -match '^[yY]') {
        Invoke-ComposeDown -WithVolumes
        Write-Host "Stack stopped and volumes removed."
    } else {
        Write-Host "Cancelled."
    }
    exit 0
}

# --- Main ---
Test-DockerAvailable
Warn-LowMemory
Ensure-DevEnv
Ensure-Models

$composeArgs = Get-ComposeArgs
$profile = if ($Split) { "split" } else { "colocated" }
Set-Content -Path $ProfileMarker -Value $profile -NoNewline

Write-Host "Starting Docker stack (profile: $profile)..."
docker compose @composeArgs up --build -d
if ($LASTEXITCODE -ne 0) { throw "docker compose up failed" }

Wait-StackHealthy -ComposeArgs $composeArgs
Show-Success -ComposeArgs $composeArgs
