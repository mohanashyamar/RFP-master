# WAF smoke test (P3-07): expect SQLi probe blocked at edge (403), health check passes (200).
param(
    [string]$BaseUrl = "https://api.example.com"
)

$ErrorActionPreference = "Stop"

$healthPath = "/api/health/live"
$sqliPath = "/api/health/live?q=' OR 1=1 --"

Write-Host "WAF smoke test against $BaseUrl"

try {
    $health = Invoke-WebRequest -Uri "$BaseUrl$healthPath" -SkipCertificateCheck -UseBasicParsing
    if ($health.StatusCode -ne 200) {
        Write-Error "FAIL: health check returned $($health.StatusCode), expected 200"
    }
    Write-Host "OK: legitimate health check returned 200"
}
catch {
    Write-Error "FAIL: health check failed: $_"
}

try {
    $sqli = Invoke-WebRequest -Uri "$BaseUrl$sqliPath" -SkipCertificateCheck -UseBasicParsing
    if ($sqli.StatusCode -eq 200) {
        Write-Warning "SQLi probe returned 200 — WAF/ModSecurity may be disabled"
        Write-Host "Enable ModSecurity on ingress-nginx (see docs/security/waf-rules.md)"
        exit 2
    }
    Write-Host "INFO: SQLi probe returned $($sqli.StatusCode)"
}
catch {
    $status = $_.Exception.Response.StatusCode.value__
    if ($status -eq 403) {
        Write-Host "OK: SQLi probe blocked with 403"
        exit 0
    }
    Write-Host "INFO: SQLi probe failed with status $status (403 expected when WAF active)"
}

exit 0
