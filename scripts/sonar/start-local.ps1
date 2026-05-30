# Start SonarQube Community Edition from a local ZIP install (not Docker).
param(
    [string]$SonarHome,
    [int]$WaitSeconds = 180
)
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\_sonar-env.ps1"
$env = Import-SonarEnv
if ($SonarHome) { $env["SONAR_HOME"] = $SonarHome }
if (-not $env["SONAR_HOME"]) {
    throw "SONAR_HOME not found. Set it in .env.sonar or pass -SonarHome."
}
if (-not (Test-Path $env["SONAR_HOME"])) {
    throw "SONAR_HOME does not exist: $($env['SONAR_HOME'])"
}
if (Wait-SonarQubeUp -SonarHostUrl $env["SONAR_HOST_URL"] -TimeoutSeconds 3) {
    Write-Host "SonarQube is already running at $($env['SONAR_HOST_URL'])"
    exit 0
}
Write-Host "Starting SonarQube from $($env['SONAR_HOME'])..."
Start-SonarQubeProcess -SonarHome $env["SONAR_HOME"]
if (-not (Wait-SonarQubeUp -SonarHostUrl $env["SONAR_HOST_URL"] -TimeoutSeconds $WaitSeconds)) {
    throw "SonarQube did not reach UP within ${WaitSeconds}s. Check logs under $($env['SONAR_HOME'])\logs"
}
Write-Host "SonarQube is ready: $($env['SONAR_HOST_URL'])"
