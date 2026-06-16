# Export open SonarQube issues for rfp-master to scripts/sonar_open_issues.json (gitignored).
param(
    [string]$SonarHostUrl,
    [string]$ProjectKey,
    [string]$OutPath,
    [int]$PageSize = 500
)
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\_sonar-env.ps1"
$env = Import-SonarEnv
if ($SonarHostUrl) { $env["SONAR_HOST_URL"] = $SonarHostUrl }
if ($ProjectKey) { $env["SONAR_PROJECT_KEY"] = $ProjectKey }
$token = $env["SONAR_TOKEN"]
if (-not $token) { throw "SONAR_TOKEN missing. Run bootstrap-local.ps1 first." }
if (-not $OutPath) {
    $OutPath = Join-Path (Get-SonarRepoRoot) "scripts\sonar_open_issues.json"
}
$headers = @{ Authorization = "Bearer $token" }
$issues = @()
$page = 1
$total = 0
do {
    $uri = "$($env['SONAR_HOST_URL'])/api/issues/search?componentKeys=$($env['SONAR_PROJECT_KEY'])&resolved=false&ps=$PageSize&p=$page"
    $resp = Invoke-RestMethod -Uri $uri -Headers $headers -TimeoutSec 60
    if ($page -eq 1) { $total = [int]$resp.total }
    foreach ($issue in @($resp.issues)) {
        $issues += [ordered]@{
            key      = $issue.key
            rule     = $issue.rule
            severity = $issue.severity
            type     = $issue.type
            component = $issue.component
            line     = $issue.line
            message  = $issue.message
            status   = $issue.status
        }
    }
    $page++
} while ($issues.Count -lt $total -and @($resp.issues).Count -gt 0)
$payload = [ordered]@{
    exportedAt  = (Get-Date).ToUniversalTime().ToString("o")
    projectKey  = $env["SONAR_PROJECT_KEY"]
    sonarHost   = $env["SONAR_HOST_URL"]
    totalOpen   = $total
    issueCount  = $issues.Count
    issues      = $issues
}
$payload | ConvertTo-Json -Depth 6 | Set-Content -Path $OutPath -Encoding UTF8
Write-Host "Exported $($issues.Count) open issues (server total=$total) to $OutPath"
