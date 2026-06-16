#Requires -Version 5.1
<#
.SYNOPSIS
  Build all SmartD Docker images for prod/share (RaaS compose).

.EXAMPLE
  .\scripts\docker\build-all.ps1

.EXAMPLE
  .\scripts\docker\build-all.ps1 -IncludeJina -DualTagApi

.EXAMPLE
  .\scripts\docker\build-all.ps1 -Registry mohanashyam1902

.EXAMPLE
  .\scripts\docker\build-all.ps1 -Up
#>
param(
    [switch]$IncludeJina,
    [switch]$SkipUi,
    [switch]$DualTagApi,
    [string]$Registry = "",
    [string]$Tag = "local",
    [switch]$SkipSyncEnv,
    [switch]$Push,
    [switch]$Up
)

$ErrorActionPreference = "Stop"

$Root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
Set-Location $Root

function Test-DockerAvailable {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        throw "Docker is not on PATH."
    }
    docker compose version 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "docker compose is not available." }
    docker info 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Docker daemon is not running." }
}

function Get-ComposeFileArgs {
    $fileArgs = @("-f", "docker-compose.yml", "-f", "docker-compose.raas.yml")
    if ($IncludeJina) { $fileArgs += "--profile", "model-jina" }
    return $fileArgs
}

function Get-ComposeEnvFileArgs {
    $envFiles = @("--env-file", "versions.env")
    if (Test-Path (Join-Path $Root ".env")) { $envFiles += "--env-file", ".env" }
    if (Test-Path (Join-Path $Root ".env.local")) { $envFiles += "--env-file", ".env.local" }
    return $envFiles
}

function Invoke-ComposeBuild {
    param([string[]]$Services)
    $composeArgs = Get-ComposeFileArgs
    $envFiles = Get-ComposeEnvFileArgs
    Write-Host "Building: $($Services -join ', ')"
    docker compose @composeArgs @envFiles build @Services
    if ($LASTEXITCODE -ne 0) { throw "docker compose build failed" }
}

function Invoke-ComposeUp {
    $composeArgs = Get-ComposeFileArgs
    $envFiles = Get-ComposeEnvFileArgs
    $upServices = @("api", "mcp-gateway", "ingest-worker", "bge")
    if (-not $SkipUi) { $upServices += "ui" }
    if ($IncludeJina) { $upServices += "model-server-jina" }
    Write-Host "Recreating: $($upServices -join ', ')"
    docker compose @composeArgs @envFiles up -d --force-recreate @upServices
    if ($LASTEXITCODE -ne 0) { throw "docker compose up failed" }
}

function Add-DualApiTag {
    $cpu = "smartd-api-cpu:$Tag"
    $legacy = "smartd-api:$Tag"
    docker image inspect $cpu 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Missing image $cpu - build api first." }
    docker tag $cpu $legacy
    Write-Host "Tagged $legacy from $cpu"
}

function Publish-Image {
    param(
        [string]$LocalName,
        [string]$RemoteName
    )
    $localRef = "${LocalName}:$Tag"
    $remoteRef = "${Registry}/${RemoteName}:$Tag"
    docker image inspect $localRef 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Skip publish (not built): $localRef"
        return
    }
    docker tag $localRef $remoteRef
    Write-Host "Tagged $remoteRef"
    if ($Push) {
        docker push $remoteRef
        if ($LASTEXITCODE -ne 0) { throw "Push failed: $remoteRef" }
        Write-Host "Pushed $remoteRef"
    }
}

Test-DockerAvailable

if (-not $SkipSyncEnv) {
    Write-Host "Syncing prod env defaults..."
    python (Join-Path $Root "scripts\sync_env.py") --profile prod --create --merge-missing
    if ($LASTEXITCODE -ne 0) { throw "sync_env failed" }
}

$services = @("api", "bge")
if (-not $SkipUi) { $services += "ui" }
if ($IncludeJina) { $services += "model-server-jina" }

Invoke-ComposeBuild -Services $services

if ($DualTagApi) { Add-DualApiTag }

if ($Registry) {
    if ($Push -and -not $env:DOCKERHUB_TOKEN) {
        Write-Host "Push requested - ensure 'docker login' succeeded or set DOCKERHUB_TOKEN."
    }
    Publish-Image -LocalName "smartd-api-cpu" -RemoteName "smartd-api-cpu"
    if ($DualTagApi) {
        Publish-Image -LocalName "smartd-api" -RemoteName "smartd-api"
    }
    if (-not $SkipUi) {
        Publish-Image -LocalName "smartd-ui" -RemoteName "smartd-ui"
    }
    Publish-Image -LocalName "smartd-bge" -RemoteName "smartd-bge"
    if ($IncludeJina) {
        Publish-Image -LocalName "smartd-jina" -RemoteName "smartd-jina"
    }
}

if ($Up) {
    Invoke-ComposeUp
} else {
    Write-Host ""
    Write-Host "Images built. Run with -Up to recreate containers, or use 'make dev' for hot-reload."
}

Write-Host ""
Write-Host "Built images:"
docker images --format "  {{.Repository}}:{{.Tag}}" | Select-String "^smartd-" | ForEach-Object { $_.Line }
