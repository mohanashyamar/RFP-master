# Run pip-audit against requirements.txt (non-zero on reported vulnerabilities).
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { $Python = "python" }
& $Python -m pip install -q pip-audit
& $Python -m pip_audit -r (Join-Path $Root "requirements.txt")
exit $LASTEXITCODE
