# Shared helpers for local SonarQube CE (ZIP install — no Docker server image).
function Get-SonarRepoRoot {
    return (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
}

function Get-SonarEnvFile {
    return Join-Path (Get-SonarRepoRoot) ".env.sonar"
}

function Import-SonarEnv {
    param([hashtable]$Defaults = @{})
    $values = @{} + $Defaults
    $envFile = Get-SonarEnvFile
    if (Test-Path $envFile) {
        Get-Content $envFile | ForEach-Object {
            if ($_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
                $values[$matches[1]] = $matches[2].Trim()
            }
        }
    }
    foreach ($key in @("SONAR_HOST_URL", "SONAR_PROJECT_KEY", "SONAR_TOKEN", "SONAR_ADMIN_USER", "SONAR_ADMIN_PASSWORD", "SONAR_HOME", "SONAR_SCANNER_HOME", "SONARQUBE_IDE_PORT")) {
        $envValue = (Get-Item -Path "Env:$key" -ErrorAction SilentlyContinue).Value
        if ($envValue) { $values[$key] = $envValue }
    }
    if (-not $values["SONAR_HOST_URL"]) { $values["SONAR_HOST_URL"] = "http://localhost:9005" }
    if (-not $values["SONAR_PROJECT_KEY"]) { $values["SONAR_PROJECT_KEY"] = "rfp-master" }
    if (-not $values["SONAR_HOME"]) {
        $candidates = @(
            "$env:USERPROFILE\Downloads\sonarqube-26.5.0.122743 (1)\sonarqube-26.5.0.122743",
            "$env:USERPROFILE\sonarqube",
            "C:\sonarqube"
        )
        foreach ($path in $candidates) {
            if (Test-Path (Join-Path $path "bin\windows-x86-64\StartSonar.bat")) {
                $values["SONAR_HOME"] = $path
                break
            }
        }
    }
    return $values
}

function Resolve-SonarScannerExe {
    param([hashtable]$Env)
    $candidates = @()
    if ($Env["SONAR_SCANNER_HOME"]) {
        $candidates += Join-Path $Env["SONAR_SCANNER_HOME"] "bin\sonar-scanner.bat"
    }
    $repoRoot = Get-SonarRepoRoot
    $sonarDir = Join-Path $repoRoot ".sonar"
    if (Test-Path $sonarDir) {
        Get-ChildItem -Path $sonarDir -Directory -Filter "sonar-scanner-*-windows-x64" -ErrorAction SilentlyContinue |
            ForEach-Object { $candidates += Join-Path $_.FullName "bin\sonar-scanner.bat" }
    }
    $candidates += @(
        (Join-Path $repoRoot ".tools\sonar-scanner\bin\sonar-scanner.bat"),
        "$env:ProgramFiles\SonarScanner\bin\sonar-scanner.bat",
        "$env:ProgramFiles\sonar-scanner\bin\sonar-scanner.bat"
    )
    $cmd = Get-Command sonar-scanner -ErrorAction SilentlyContinue
    if ($cmd) { $candidates += $cmd.Source }
    foreach ($path in $candidates) {
        if ($path -and (Test-Path $path)) { return $path }
    }
    return $null
}

function Test-SonarHomePath {
    param([string]$SonarHome)
    if ($SonarHome -match '[()]') {
        Write-Warning 'SONAR_HOME contains parentheses; StartSonar.bat fails on Windows. Using direct Java launch.'
        return $false
    }
    return $true
}

function Get-SonarApplicationJar {
    param([string]$SonarHome)
    $jar = Get-ChildItem -Path (Join-Path $SonarHome "lib") -Filter "sonar-application-*.jar" -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $jar) { throw "sonar-application jar not found under $SonarHome\lib" }
    return $jar.FullName
}

function Get-SonarJavaExe {
    if ($env:SONAR_JAVA_PATH -and (Test-Path $env:SONAR_JAVA_PATH)) { return $env:SONAR_JAVA_PATH }
    $java = Get-Command java -ErrorAction SilentlyContinue
    if (-not $java) { throw "java not found on PATH. Install JDK 17+ or set SONAR_JAVA_PATH." }
    return $java.Source
}

function Get-SonarQubeProcess {
    Get-CimInstance Win32_Process -Filter "Name='java.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like '*org.sonar.application.App*' }
}

function Start-SonarQubeProcess {
    param([string]$SonarHome)
    if (Get-SonarQubeProcess) {
        Write-Host "SonarQube application process already running."
        return
    }
    $useBatch = Test-SonarHomePath -SonarHome $SonarHome
    if ($useBatch) {
        $startBat = Join-Path $SonarHome "bin\windows-x86-64\StartSonar.bat"
        if (Test-Path $startBat) {
            Start-Process -FilePath $startBat -WorkingDirectory (Split-Path $startBat) -WindowStyle Minimized
            return
        }
    }
    $javaExe = Get-SonarJavaExe
    $jar = Get-SonarApplicationJar -SonarHome $SonarHome
    $args = @(
        "-Xms8m", "-Xmx32m",
        "-Djava.awt.headless=true",
        "--add-exports=java.base/jdk.internal.ref=ALL-UNNAMED",
        "--add-opens=java.base/java.lang=ALL-UNNAMED",
        "--add-opens=java.base/java.nio=ALL-UNNAMED",
        "--add-opens=java.base/sun.nio.ch=ALL-UNNAMED",
        "--add-opens=java.management/sun.management=ALL-UNNAMED",
        "--add-opens=jdk.management/com.sun.management.internal=ALL-UNNAMED",
        "-cp", $jar,
        "org.sonar.application.App"
    )
    Write-Host 'Launching SonarQube via Java (path-safe).'
    Start-Process -FilePath $javaExe -ArgumentList $args -WorkingDirectory $SonarHome -WindowStyle Hidden
}

function Stop-SonarQubeProcess {
    $processes = @(Get-SonarQubeProcess)
    if (-not $processes) {
        Write-Host "No SonarQube application process found."
        return
    }
    foreach ($proc in $processes) {
        Write-Host "Stopping SonarQube PID $($proc.ProcessId)..."
        Stop-Process -Id $proc.ProcessId -Force -ErrorAction SilentlyContinue
    }
}

function Invoke-GitLines {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$GitArgs)
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $output = & git @GitArgs 2>&1
        if ($null -eq $output) {
            return @()
        }
        return @($output | ForEach-Object {
            if ($_ -is [System.Management.Automation.ErrorRecord]) {
                $_.ToString()
            } else {
                [string]$_
            }
        } | Where-Object { $_ -and $_.Trim() })
    } finally {
        $ErrorActionPreference = $prevEap
    }
}

function Wait-SonarQubeUp {
    param(
        [string]$SonarHostUrl,
        [int]$TimeoutSeconds = 180
    )
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            $status = Invoke-RestMethod -Uri "$SonarHostUrl/api/system/status" -TimeoutSec 5
            Write-Host "SonarQube status: $($status.status)"
            if ($status.status -eq "UP") { return $true }
        } catch {
        Write-Host ('Waiting for SonarQube at ' + $SonarHostUrl)
        }
        Start-Sleep -Seconds 5
    }
    return $false
}

function Invoke-SonarApiGet {
    param(
        [hashtable]$Env,
        [string]$Path,
        [hashtable]$Query = @{}
    )
    if (-not $Env["SONAR_TOKEN"]) {
        throw "SONAR_TOKEN missing for SonarQube API call."
    }
    $headers = @{ Authorization = "Bearer $($Env['SONAR_TOKEN'])" }
    $queryString = ($Query.GetEnumerator() | ForEach-Object {
        "$($_.Key)=$([uri]::EscapeDataString([string]$_.Value))"
    }) -join "&"
    $uri = "$($Env['SONAR_HOST_URL'])$Path"
    if ($queryString) { $uri = "$uri`?$queryString" }
    return Invoke-RestMethod -Uri $uri -Headers $headers -TimeoutSec 60
}

function Wait-SonarAnalysisComplete {
    param(
        [hashtable]$Env,
        [int]$TimeoutSeconds = 900
    )
    $projectKey = $Env["SONAR_PROJECT_KEY"]
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        $response = Invoke-SonarApiGet -Env $Env -Path "/api/ce/activity" -Query @{
            component = $projectKey
            status = "IN_PROGRESS,PENDING"
            type = "REPORT"
        }
        $activeTasks = @($response.tasks)
        if ($activeTasks.Count -eq 0) {
            Write-Host "SonarQube CE analysis queue is idle for $projectKey."
            return $true
        }
        $latest = $activeTasks | Sort-Object -Property submittedAt -Descending | Select-Object -First 1
        Write-Host "Waiting for CE analysis ($($latest.status)) task=$($latest.id) ..."
        Start-Sleep -Seconds 5
    }
    Write-Warning "Timed out after ${TimeoutSeconds}s waiting for SonarQube analysis to finish."
    return $false
}

function Write-SonarDashboardSummary {
    param([hashtable]$Env)
    $projectKey = $Env["SONAR_PROJECT_KEY"]
    $baseUrl = $Env["SONAR_HOST_URL"]
    $blockers = 0
    $hotspots = 0
    try {
        $issueResponse = Invoke-SonarApiGet -Env $Env -Path "/api/issues/search" -Query @{
            componentKeys = $projectKey
            resolved = "false"
            severities = "BLOCKER"
            ps = "1"
        }
        $blockers = [int]$issueResponse.paging.total
    } catch {
        Write-Warning "Could not fetch blocker count: $($_.Exception.Message)"
    }
    try {
        $hotspotResponse = Invoke-SonarApiGet -Env $Env -Path "/api/hotspots/search" -Query @{
            projectKey = $projectKey
            status = "TO_REVIEW"
            ps = "1"
        }
        $hotspots = [int]$hotspotResponse.paging.total
    } catch {
        Write-Warning "Could not fetch hotspot count: $($_.Exception.Message)"
    }
    Write-Host ""
    Write-Host "Dashboard: $baseUrl/dashboard?id=$projectKey"
    Write-Host "  Open BLOCKER issues: $blockers"
    Write-Host "  Security hotspots (TO_REVIEW): $hotspots"
}
