#Requires -Version 5.1
# Dev stack preflight — resolve ports and write .env.local
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
python (Join-Path $PSScriptRoot "dev_stack_preflight.py") @args
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
