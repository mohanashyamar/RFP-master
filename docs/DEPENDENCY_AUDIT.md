# Dependency audit

Run before each release and monthly on production deployments.

## Command

```powershell
cd d:\Workspace\RFP-master
.\.venv\Scripts\pip install pip-audit
.\.venv\Scripts\pip-audit -r requirements.txt
```

Or:

```bash
pip install pip-audit
pip-audit -r requirements.txt
```

## Policy

- Versions are pinned in `requirements.txt`.
- Fix or document CVEs with severity **High** or **Critical** before production sign-off.
- Record audit date and outcome in the release checklist.

## Automation

```powershell
.\scripts\run_pip_audit.ps1
```

Exit code is non-zero when `pip-audit` reports vulnerabilities.
