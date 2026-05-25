# Patches local SonarQube conf/sonar.properties with serverBaseURL (requires full restart).
param(
    [string]$SonarHome = "$env:USERPROFILE\Downloads\sonarqube-26.5.0.122743 (1)\sonarqube-26.5.0.122743",
    [string]$ServerBaseUrl = "http://localhost:9005"
)
$ErrorActionPreference = "Stop"
$propsPath = Join-Path $SonarHome "conf\sonar.properties"
if (-not (Test-Path $propsPath)) {
    throw "sonar.properties not found: $propsPath"
}
$content = Get-Content -Path $propsPath -Raw
$line = "sonar.core.serverBaseURL=$ServerBaseUrl"
if ($content -match '(?m)^sonar\.core\.serverBaseURL=') {
    $content = $content -replace '(?m)^sonar\.core\.serverBaseURL=.*$', $line
} else {
    $content = $content.TrimEnd() + "`r`n`r`n# Local instance (added by scripts/sonar/patch-sonar-properties.ps1)`r`n$line`r`n"
}
Set-Content -Path $propsPath -Value $content -NoNewline
Write-Host "Updated $propsPath"
Write-Host "Restart SonarQube for this change to apply (full stop/start, not api/system/restart only)."
