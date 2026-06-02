#Requires -Version 5.1
# Shared helpers for run-docker-dev.ps1 and setup-from-zip.ps1.
# Dot-source after setting: $SmartdRoot, $SmartdComposeArgs, $SmartdTimeoutSec, $SmartdNoBrowser

function Get-SmartdDevComposeFileArgs {
    return @(
        "-f", "docker-compose.yml",
        "-f", "docker-compose.raas.yml",
        "-f", "docker-compose.dev.yml"
    )
}

function Test-SmartdDockerAvailable {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw "Docker is not installed or not on PATH. Install Docker Desktop."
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

function Test-SmartdPythonAvailable {
    if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
        throw "Python 3.11+ is not on PATH. Install from https://www.python.org/downloads/"
    }
    $version = python -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"
    if ($LASTEXITCODE -ne 0) { throw "Could not run python." }
    $parts = $version.Split(".")
    $major = [int]$parts[0]
    $minor = [int]$parts[1]
    if ($major -lt 3 -or ($major -eq 3 -and $minor -lt 11)) {
        throw "Python 3.11+ required (found $version)."
    }
}

function Install-SmartdPythonBootstrap {
    Write-Host "Installing minimal Python dependency (python-dotenv)..."
    python -m pip install --upgrade pip --quiet
    if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed" }
    python -m pip install "python-dotenv>=1.2" --quiet
    if ($LASTEXITCODE -ne 0) { throw "pip install python-dotenv failed" }
}

function Import-SmartdEnvLocalFile {
    $localPath = Join-Path $SmartdRoot ".env.local"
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

function Invoke-SmartdDevEnvSync {
    Write-Host "Syncing compose defaults into .env..."
    python (Join-Path $SmartdRoot "scripts\sync_env.py") --profile dev --create --merge-missing
    if ($LASTEXITCODE -ne 0) { throw "sync_env failed" }
    python (Join-Path $SmartdRoot "scripts\sync_env.py") --profile dev --check
    if ($LASTEXITCODE -ne 0) { throw "sync_env check failed — .env missing required keys" }
}

function Invoke-SmartdDevPreflight {
    Write-Host "Resolving dev stack ports and URLs..."
    python (Join-Path $SmartdRoot "scripts\dev_stack_preflight.py") --for-compose-up
    if ($LASTEXITCODE -ne 0) { throw "dev_stack_preflight failed" }
    Import-SmartdEnvLocalFile
}

function Show-SmartdModelCacheHint {
    $cacheDir = Join-Path $SmartdRoot ".data\model-server-bge-hf"
    if (Test-Path $cacheDir) {
        $hasHub = @(Get-ChildItem -Path $cacheDir -Recurse -Directory -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -eq 'hub' }).Count -gt 0
        if ($hasHub) {
            Write-Host "Model-server HF cache present at .data/model-server-bge-hf."
            return
        }
    }
    Write-Host "First model-server start will download weights into .data/model-server-bge-hf (one-time; large download)."
}

function Get-SmartdComposeEnvFileArgs {
    $envFiles = @()
    if (Test-Path (Join-Path $SmartdRoot ".env")) { $envFiles += "--env-file", ".env" }
    if (Test-Path (Join-Path $SmartdRoot ".env.local")) { $envFiles += "--env-file", ".env.local" }
    return $envFiles
}

function Test-SmartdApiImageMissing {
    $imageId = docker images -q smartd-api-cpu:local 2>$null
    if (-not $imageId) { $imageId = docker images -q smartd-api:local }
    return [string]::IsNullOrWhiteSpace($imageId)
}

function Invoke-SmartdDevImageBuild {
    param([switch]$IncludeJina)
    $services = @("api", "mcp-gateway", "ingest-worker", "model-server-bge")
    if ($IncludeJina) { $services += "model-server-jina" }
    $profileArgs = @()
    if ($IncludeJina) { $profileArgs = @("--profile", "model-jina") }
    $envFiles = Get-SmartdComposeEnvFileArgs
    Write-Host "Building images ($($services -join ', ')) — first run may take 20-45 minutes."
    docker compose @SmartdComposeArgs @profileArgs @envFiles build @services
    if ($LASTEXITCODE -ne 0) { throw "docker compose build failed" }
}

function Wait-SmartdHttpUrl {
    param([string]$Url, [string]$Label)
    $elapsed = 0
    while ($elapsed -lt $SmartdTimeoutSec) {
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

function Wait-SmartdApiHealth {
    Write-Host "Waiting for API health..."
    $elapsed = 0
    while ($elapsed -lt $SmartdTimeoutSec) {
        docker compose @SmartdComposeArgs exec -T api curl -fsS http://127.0.0.1:8000/api/health 2>$null | Out-Null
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

function Wait-SmartdStackHealthy {
    Wait-SmartdApiHealth
    $mcpHealth = if ($env:SMARTD_PUBLIC_MCP_URL) {
        $u = $env:SMARTD_PUBLIC_MCP_URL.TrimEnd("/")
        if ($u.EndsWith("/mcp")) { $u.Substring(0, $u.Length - 4) + "/health" } else { "$u/health" }
    } else {
        $mcpPort = if ($env:MCP_HOST_PORT) { $env:MCP_HOST_PORT } else { "8081" }
        "http://127.0.0.1:${mcpPort}/health"
    }
    Wait-SmartdHttpUrl -Url $mcpHealth -Label "MCP gateway"
    $chromaPort = if ($env:CHROMA_HOST_PORT) { $env:CHROMA_HOST_PORT } else { "8100" }
    try {
        Wait-SmartdHttpUrl -Url "http://127.0.0.1:${chromaPort}/api/v2/heartbeat" -Label "Chroma"
    } catch {
        Write-Host "  (Chroma heartbeat not reachable on host :$chromaPort - OK if only used in-container)"
    }
}

function Invoke-SmartdComposeTeardown {
    param([switch]$WithVolumes)
    $downArgs = @("down", "--remove-orphans")
    if ($WithVolumes) { $downArgs += "-v" }
    $envFiles = Get-SmartdComposeEnvFileArgs
    docker compose @SmartdComposeArgs @envFiles @downArgs
}

function Show-SmartdStackSuccess {
    param(
        [string]$StopHint = ".\run-docker-dev.ps1 -Stop",
        [string]$FreshHint = ".\run-docker-dev.ps1 -Fresh"
    )
    $uiUrl = if ($env:SMARTD_PUBLIC_UI_URL) { $env:SMARTD_PUBLIC_UI_URL } else {
        $p = if ($env:SMARTD_HTTP_PORT) { $env:SMARTD_HTTP_PORT } else { "8080" }
        "http://localhost:$p"
    }
    Write-Host ""
    Write-Host "Stack is ready."
    $py = @"
import sys
sys.path.insert(0, r'$SmartdRoot\src')
from local_rag.runtime.public_urls import format_stack_summary_lines
for line in format_stack_summary_lines():
    print(line)
"@
    python -c $py
    Write-Host ""
    Write-Host "Live reload: edit src/, api/, models/, config/ — no restart needed."
    Write-Host "Reset Chroma volume:  .\scripts\chroma-reset.ps1"
    Write-Host "Stop:                 $StopHint"
    Write-Host "Full down+up:         $FreshHint"
    if (-not $SmartdNoBrowser) {
        Start-Process $uiUrl
    }
}

function Warn-SmartdLowMemory {
    try {
        if ($IsLinux -or $IsMacOS) { return }
        $cs = Get-CimInstance Win32_ComputerSystem -ErrorAction Stop
        $gb = [math]::Round($cs.TotalPhysicalMemory / 1GB, 1)
        if ($gb -lt 24) {
            Write-Host "Warning: system RAM is about ${gb} GB. RaaS stack needs Chroma + model-server + API; close other apps if startup fails."
        }
    } catch {
        # optional
    }
}
