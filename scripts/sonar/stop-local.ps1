# Stop SonarQube Community Edition (local ZIP install).
param([string]$SonarHome)
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\_sonar-env.ps1"
$env = Import-SonarEnv
if ($SonarHome) { $env["SONAR_HOME"] = $SonarHome }
Stop-SonarQubeProcess
Write-Host "Stop command sent."
