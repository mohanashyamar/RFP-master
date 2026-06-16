# Run the full deploy checklist (migrations, k8s prep, optional cluster apply).
# Usage:
#   .\scripts\ops\run-deploy-checklist.ps1
#   .\scripts\ops\run-deploy-checklist.ps1 -SkipDocker
#   .\scripts\ops\run-deploy-checklist.ps1 -SkipKubernetes
#   .\scripts\ops\run-deploy-checklist.ps1 -TenantOrgId acme -TenantTier growth

param(
    [switch]$SkipDocker,
    [switch]$SkipKubernetes,
    [string]$TenantOrgId = "acme",
    [ValidateSet("starter", "growth", "enterprise")]
    [string]$TenantTier = "growth",
    [int]$PostgresWaitSeconds = 90
)

$ErrorActionPreference = "Stop"
$Root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
Set-Location $Root

function Write-Step([string]$Message) {
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Test-KubectlCluster {
    try {
        kubectl cluster-info --request-timeout=5s 2>$null | Out-Null
        return $LASTEXITCODE -eq 0
    } catch {
        return $false
    }
}

function Get-DotEnvValue([string]$Key) {
    $envFile = Join-Path $Root ".env"
    if (-not (Test-Path $envFile)) { return "" }
    foreach ($line in Get-Content $envFile) {
        $trimmed = $line.Trim()
        if ($trimmed -match "^\s*#") { continue }
        if ($trimmed -match "^${Key}=(.*)$") {
            return $Matches[1].Trim().Trim('"').Trim("'")
        }
    }
    return ""
}

$PostgresUser = Get-DotEnvValue "POSTGRES_USER"
if (-not $PostgresUser) { $PostgresUser = "smartd" }
$PostgresDb = Get-DotEnvValue "POSTGRES_DB"
if (-not $PostgresDb) { $PostgresDb = "smartd" }

function Test-ComposeExec {
    param([string[]]$ComposeCommand)
    $composeArgs = @("--env-file", "versions.env")
    if (Test-Path ".env") { $composeArgs += @("--env-file", ".env") }
    if (Test-Path ".env.local") { $composeArgs += @("--env-file", ".env.local") }
    $composeArgs += @("-f", "docker-compose.yml", "-f", "docker-compose.raas.yml", "-f", "docker-compose.migrate.yml", "--profile", "pgvector")
    $composeArgs += $ComposeCommand
    & docker compose @composeArgs 2>$null | Out-Null
    return $LASTEXITCODE -eq 0
}

function Invoke-Compose {
    param([string[]]$ComposeCommand)
    $composeArgs = @(
        "--env-file", "versions.env"
    )
    if (Test-Path ".env") { $composeArgs += @("--env-file", ".env") }
    if (Test-Path ".env.local") { $composeArgs += @("--env-file", ".env.local") }
    $composeFiles = @("-f", "docker-compose.yml", "-f", "docker-compose.raas.yml", "-f", "docker-compose.migrate.yml", "--profile", "pgvector")
    $composeArgs += $composeFiles
    $composeArgs += $ComposeCommand
    & docker compose @composeArgs
    if ($LASTEXITCODE -ne 0) { throw "docker compose failed: $($ComposeCommand -join ' ')" }
}

Write-Step "Refresh k8s identity secret file"
& "$Root/scripts/k8s/create-identity-secret.ps1"
if ($LASTEXITCODE -ne 0) { throw "create-identity-secret.ps1 failed" }

if (-not $SkipDocker) {
    Write-Step "Start Postgres (RaaS overlay)"
    Invoke-Compose @("up", "-d", "postgres")

    Write-Step "Wait for Postgres readiness"
    $deadline = (Get-Date).AddSeconds($PostgresWaitSeconds)
    $ready = $false
    while ((Get-Date) -lt $deadline) {
        if (Test-ComposeExec @("exec", "-T", "postgres", "pg_isready", "-U", $PostgresUser)) {
            $ready = $true
            break
        }
        Start-Sleep -Seconds 3
    }
    if (-not $ready) {
        throw "Postgres did not become ready within ${PostgresWaitSeconds}s"
    }
    Write-Host "Postgres is ready."

    Write-Step "Alembic upgrade (management + pgvector via host Python)"
    python "$Root/scripts/ops/run_local_migrations.py"
    if ($LASTEXITCODE -ne 0) { throw "run_local_migrations.py failed" }

    Write-Step "Verify management schema"
    $tables = & docker compose --env-file versions.env $(if (Test-Path ".env") { "--env-file", ".env" }) `
        -f docker-compose.yml -f docker-compose.raas.yml -f docker-compose.migrate.yml --profile pgvector `
        exec -T postgres psql -U $PostgresUser -d $PostgresDb -tAc `
        "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1;"
    if ($LASTEXITCODE -ne 0) { throw "psql table listing failed" }
    Write-Host $tables
    $tableBlob = if ($tables -is [array]) { ($tables -join " ") } else { [string]$tables }
    foreach ($required in @(
            "organizations", "data_audit_log", "api_key_orgs", "kb_chunks",
            "org_prompt_config", "org_collection_prompts"
        )) {
        if ($tableBlob -notlike "*${required}*") {
            throw "Expected table '$required' not found after migration"
        }
    }
    Write-Host "Required management and vector tables present."

    Write-Step "Alembic management version (expect >= 028)"
    $mgmtVersion = & docker compose --env-file versions.env $(if (Test-Path ".env") { "--env-file", ".env" }) `
        -f docker-compose.yml -f docker-compose.raas.yml -f docker-compose.migrate.yml --profile pgvector `
        exec -T postgres psql -U $PostgresUser -d $PostgresDb -tAc "SELECT version_num FROM alembic_version LIMIT 1;"
    if ($LASTEXITCODE -ne 0) { throw "alembic_version query failed" }
    $mgmtVersion = ($mgmtVersion | Out-String).Trim()
    Write-Host "Management alembic version: $mgmtVersion"
    if ($mgmtVersion -notmatch '^\d+$' -or [int]$mgmtVersion -lt 28) {
        throw "Expected alembic management version >= 028, got '$mgmtVersion'"
    }

    Write-Step "Alembic versions"
    & docker compose --env-file versions.env $(if (Test-Path ".env") { "--env-file", ".env" }) `
        -f docker-compose.yml -f docker-compose.raas.yml -f docker-compose.migrate.yml --profile pgvector `
        exec -T postgres psql -U $PostgresUser -d $PostgresDb -tAc "SELECT 'mgmt=' || version_num FROM alembic_version; SELECT 'vector=' || version_num FROM alembic_version_vector;"
} else {
    Write-Host "Skipping Docker/migrations (-SkipDocker)."
}

if (-not $SkipKubernetes) {
    if (-not (Test-KubectlCluster)) {
        Write-Host ""
        Write-Host "WARNING: No Kubernetes cluster reachable. Skipping k8s-apply and tenant provisioning." -ForegroundColor Yellow
        Write-Host "Enable Docker Desktop Kubernetes or configure kubectl, then re-run with -SkipDocker only."
    } else {
        Write-Step "Preview k8s diff"
        kubectl diff -k k8s/ 2>&1 | Out-Host

        Write-Step "Apply platform manifests (make k8s-apply equivalent)"
        kubectl apply -k k8s/
        if ($LASTEXITCODE -ne 0) { throw "kubectl apply -k k8s/ failed" }

        Write-Step "Wait for core platform pods"
        kubectl wait --for=condition=available deployment/smartd-api --timeout=300s 2>$null
        kubectl get pods
        kubectl get hpa 2>$null
        kubectl get pvc

        if ($TenantOrgId) {
            Write-Step "Provision tenant ORG_ID=$TenantOrgId TIER=$TenantTier"
            $env:ORG_ID = $TenantOrgId
            $env:TIER = $TenantTier
            $env:K8S_SECRET_KUBECTL_APPLY = "1"
            & "$Root/scripts/k8s/create-identity-secret.ps1"
            if (Get-Command bash -ErrorAction SilentlyContinue) {
                bash "$Root/scripts/k8s/provision-tenant.sh"
            } else {
                & "$Root/scripts/k8s/provision-tenant.ps1" -OrgId $TenantOrgId -Tier $TenantTier
            }
            if ($LASTEXITCODE -ne 0) { throw "tenant provisioning failed" }

            $tenantNs = python -c "import sys; sys.path.insert(0, r'$Root/src'); from local_rag.runtime.tenant_namespace import tenant_k8s_namespace; print(tenant_k8s_namespace('$TenantOrgId'))"
            kubectl get namespaces -l smartd.io/tier
            kubectl describe resourcequota tenant-quota -n $tenantNs
            kubectl get pods -n $tenantNs
        }
    }
} else {
    Write-Host "Skipping Kubernetes (-SkipKubernetes)."
}

Write-Step "Deploy checklist finished"
Write-Host "See docs/runbooks/deploy-checklist.md for manual verification commands."
