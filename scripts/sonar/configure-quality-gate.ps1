# Configure SonarQube CE quality gate focused on new code (enterprise incremental enforcement).
param(
    [string]$SonarHostUrl,
    [string]$ProjectKey,
    [string]$GateName = "RAG Studio New Code",
    [int]$MinNewCoverage = 60,
    [string]$AdminUser = $env:SONAR_ADMIN_USER,
    [string]$AdminPassword = $env:SONAR_ADMIN_PASSWORD
)
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\_sonar-env.ps1"
$env = Import-SonarEnv
if ($SonarHostUrl) { $env["SONAR_HOST_URL"] = $SonarHostUrl }
if ($ProjectKey) { $env["SONAR_PROJECT_KEY"] = $ProjectKey }
if (-not $AdminUser) { $AdminUser = $env["SONAR_ADMIN_USER"] }
if (-not $AdminUser) { $AdminUser = "admin" }
if (-not $AdminPassword) { $AdminPassword = $env["SONAR_ADMIN_PASSWORD"] }
if (-not $AdminPassword) { throw "SONAR_ADMIN_PASSWORD required in .env.sonar" }
$pair = "${AdminUser}:${AdminPassword}"
$b64 = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes($pair))
$headers = @{ Authorization = "Basic $b64" }
function Invoke-SonarAdmin {
    param([string]$Method = "Get", [string]$Uri, [hashtable]$Body)
    if ($Body) {
        return Invoke-RestMethod -Method $Method -Uri $Uri -Headers $headers -Body $Body -TimeoutSec 30
    }
    return Invoke-RestMethod -Method $Method -Uri $Uri -Headers $headers -TimeoutSec 30
}
function Test-QualityGateExists {
    param([string]$Name)
    $gates = Invoke-SonarAdmin -Uri "$($env['SONAR_HOST_URL'])/api/qualitygates/list"
    return @($gates.qualitygates) | Where-Object { $_.name -eq $Name } | Select-Object -First 1
}
function Ensure-QualityGateCondition {
    param(
        [string]$GateName,
        [string]$Metric,
        [string]$Op,
        [string]$ErrorThreshold
    )
    $encoded = [uri]::EscapeDataString($GateName)
    $conditions = Invoke-SonarAdmin -Uri "$($env['SONAR_HOST_URL'])/api/qualitygates/show?name=$encoded"
    $exists = @($conditions.conditions) | Where-Object {
        $_.metric -eq $Metric -and $_.op -eq $Op -and [string]$_.error -eq [string]$ErrorThreshold
    }
    if ($exists) {
        Write-Host "  Condition exists: $Metric $Op $ErrorThreshold"
        return
    }
    try {
        Invoke-SonarAdmin -Method Post -Uri "$($env['SONAR_HOST_URL'])/api/qualitygates/create_condition" -Body @{
            gateName = $GateName
            metric   = $Metric
            op       = $Op
            error    = $ErrorThreshold
        } | Out-Null
        Write-Host "  Added condition: $Metric $Op $ErrorThreshold"
    } catch {
        Write-Warning "  Could not add condition $Metric $Op $ErrorThreshold : $_"
    }
}
Write-Host "Configuring quality gate '$GateName' on $($env['SONAR_HOST_URL'])..."
$existing = Test-QualityGateExists -Name $GateName
if (-not $existing) {
    Invoke-SonarAdmin -Method Post -Uri "$($env['SONAR_HOST_URL'])/api/qualitygates/create" -Body @{ name = $GateName } | Out-Null
    Write-Host "Created quality gate '$GateName'"
} else {
    Write-Host "Quality gate '$GateName' already exists"
}
Ensure-QualityGateCondition -GateName $GateName -Metric "new_blocker_violations" -Op "GT" -ErrorThreshold "0"
Ensure-QualityGateCondition -GateName $GateName -Metric "new_critical_violations" -Op "GT" -ErrorThreshold "0"
Ensure-QualityGateCondition -GateName $GateName -Metric "new_vulnerabilities" -Op "GT" -ErrorThreshold "0"
$encoded = [uri]::EscapeDataString($GateName)
$gateShow = Invoke-SonarAdmin -Uri "$($env['SONAR_HOST_URL'])/api/qualitygates/show?name=$encoded"
$covCond = @($gateShow.conditions) | Where-Object { $_.metric -eq "new_coverage" } | Select-Object -First 1
if ($covCond) {
    Write-Host "  new_coverage already set: $($covCond.op) $($covCond.error) (CAYC default; target was LT $MinNewCoverage)"
} else {
    Ensure-QualityGateCondition -GateName $GateName -Metric "new_coverage" -Op "LT" -ErrorThreshold ([string]$MinNewCoverage)
}
try {
    Invoke-SonarAdmin -Method Post -Uri "$($env['SONAR_HOST_URL'])/api/qualitygates/select" -Body @{
        gateName   = $GateName
        projectKey = $env["SONAR_PROJECT_KEY"]
    } | Out-Null
    Write-Host "Assigned gate to project $($env['SONAR_PROJECT_KEY'])"
} catch {
    Write-Warning "Could not assign gate to project: $_"
}
try {
    Invoke-SonarAdmin -Method Post -Uri "$($env['SONAR_HOST_URL'])/api/new_code_periods/set" -Body @{
        project = $env["SONAR_PROJECT_KEY"]
        type    = "PREVIOUS_VERSION"
    } | Out-Null
    Write-Host "New code period: PREVIOUS_VERSION for $($env['SONAR_PROJECT_KEY'])"
} catch {
    Write-Warning "Could not set new code period (may require prior analysis): $_"
}
Write-Host "Quality gate configuration complete."
