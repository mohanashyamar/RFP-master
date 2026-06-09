# Wait for docker compose api + MCP (mcp-gateway:8081) health (run from repo root).
param(
    [string]$McpUrl = "http://127.0.0.1:8081/health",
    [int]$TimeoutSec = 300
)

$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
Set-Location $Root

function Wait-Url {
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
        }
    }
    throw "Timeout waiting for $Label at $Url"
}

Write-Host "Waiting for API health (docker compose exec)"
$elapsed = 0
$apiOk = $false
while ($elapsed -lt $TimeoutSec -and -not $apiOk) {
    try {
        docker compose exec -T api curl -fsS http://127.0.0.1:8000/api/health | Out-Null
        Write-Host "OK api (in container)"
        $apiOk = $true
    } catch {
        Start-Sleep -Seconds 5
        $elapsed += 5
    }
}
if (-not $apiOk) { throw "Timeout waiting for api inside compose network" }
Write-Host "Waiting for MCP gateway health: $McpUrl"
Wait-Url -Url $McpUrl -Label "mcp"
Write-Host "Compose smoke passed."
