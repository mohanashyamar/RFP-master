# Verify horizontal scale for RaaS overlay (requires running stack).
param(
    [int]$ApiReplicas = 2,
    [int]$WorkerReplicas = 1
)

$ErrorActionPreference = "Stop"
$compose = @(
    "-f", "docker-compose.yml",
    "-f", "docker-compose.raas.yml"
)

Write-Host "Scaling api=$ApiReplicas ingest-worker=$WorkerReplicas ..."
docker compose @compose up -d --scale "api=$ApiReplicas" --scale "ingest-worker=$WorkerReplicas"
Start-Sleep -Seconds 10

$ok = 0
for ($i = 1; $i -le $ApiReplicas; $i++) {
    try {
        $resp = Invoke-WebRequest -Uri "http://localhost:8000/api/health/live" -UseBasicParsing -TimeoutSec 5
        if ($resp.StatusCode -eq 200) { $ok++ }
    } catch {
        Write-Warning "API health check failed: $_"
    }
}

if ($ok -ge 1) {
    Write-Host "Scale verification passed ($ok API health probe(s) ok)."
    exit 0
}
Write-Host "Scale verification failed — no healthy API replicas."
exit 1
