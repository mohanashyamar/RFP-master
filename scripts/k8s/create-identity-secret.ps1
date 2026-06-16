# Create or update the smartd-identity Secret in the current kubectl context.
# Reads JWT_SECRET_KEY, DATABASE_URL, POSTGRES_* from repo-root .env when set;
# otherwise generates dev-safe random values (Postgres password + JWT).
#
# Usage:
#   .\scripts\k8s\create-identity-secret.ps1
#   .\scripts\k8s\create-identity-secret.ps1 -Namespace smartd -DryRun

param(
    [string]$Namespace = "default",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$Root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
$EnvFile = Join-Path $Root ".env"

function Get-DotEnvValue([string]$Key) {
    if (-not (Test-Path $EnvFile)) { return "" }
    foreach ($line in Get-Content $EnvFile) {
        $trimmed = $line.Trim()
        if ($trimmed -match "^\s*#") { continue }
        if ($trimmed -match "^${Key}=(.*)$") {
            return $Matches[1].Trim().Trim('"').Trim("'")
        }
    }
    return ""
}

function New-RandomBase64([int]$Bytes) {
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $buf = New-Object byte[] $Bytes
    $rng.GetBytes($buf)
    return [Convert]::ToBase64String($buf)
}

$postgresUser = Get-DotEnvValue "POSTGRES_USER"
if (-not $postgresUser) { $postgresUser = "smartd" }
$postgresDb = Get-DotEnvValue "POSTGRES_DB"
if (-not $postgresDb) { $postgresDb = "smartd" }
$postgresPassword = Get-DotEnvValue "POSTGRES_PASSWORD"
if (-not $postgresPassword) {
    $postgresPassword = New-RandomBase64 18
    Write-Host "Generated POSTGRES_PASSWORD (not in .env)."
}
$jwtSecret = Get-DotEnvValue "JWT_SECRET_KEY"
if (-not $jwtSecret) {
    $jwtSecret = New-RandomBase64 48
    Write-Host "Generated JWT_SECRET_KEY (not in .env)."
}
$databaseUrl = Get-DotEnvValue "DATABASE_URL"
if (-not $databaseUrl) {
    $encoded = [uri]::EscapeDataString($postgresPassword)
    $databaseUrl = "postgresql://${postgresUser}:${encoded}@postgres:5432/${postgresDb}"
}
$pgvectorDsn = Get-DotEnvValue "PGVECTOR_DSN"
if (-not $pgvectorDsn) { $pgvectorDsn = $databaseUrl }
$apiKeys = Get-DotEnvValue "SMARTD_API_KEYS"

$secretEnv = Join-Path $Root "k8s\identity.secret.env"
$secretLines = @(
    "JWT_SECRET_KEY=$jwtSecret"
    "DATABASE_URL=$databaseUrl"
    "PGVECTOR_DSN=$pgvectorDsn"
    "POSTGRES_USER=$postgresUser"
    "POSTGRES_PASSWORD=$postgresPassword"
    "POSTGRES_DB=$postgresDb"
)
if ($apiKeys) {
    $secretLines += "SMARTD_API_KEYS=$apiKeys"
}
$secretLines | Set-Content -Path $secretEnv -Encoding utf8
Write-Host "Wrote $secretEnv (used by kustomize secretGenerator)."

$kubectlArgs = @(
    "create", "secret", "generic", "smartd-identity",
    "--namespace", $Namespace,
    "--from-literal=JWT_SECRET_KEY=$jwtSecret",
    "--from-literal=DATABASE_URL=$databaseUrl",
    "--from-literal=PGVECTOR_DSN=$pgvectorDsn",
    "--from-literal=POSTGRES_USER=$postgresUser",
    "--from-literal=POSTGRES_PASSWORD=$postgresPassword",
    "--from-literal=POSTGRES_DB=$postgresDb"
)
if ($apiKeys) {
    $kubectlArgs += "--from-literal=SMARTD_API_KEYS=$apiKeys"
}
$kubectlArgs += @("--dry-run=client", "-o", "yaml")

$yaml = & kubectl @kubectlArgs
if ($LASTEXITCODE -ne 0) {
    throw "kubectl failed - is kubectl installed and configured?"
}

if ($DryRun) {
    $yaml
    exit 0
}

if ($env:K8S_SECRET_KUBECTL_APPLY -eq "1") {
    $yaml | kubectl apply -f -
    if ($LASTEXITCODE -ne 0) { throw "kubectl apply failed." }
    Write-Host "Applied secret smartd-identity in namespace $Namespace (kubectl fallback)."
}
