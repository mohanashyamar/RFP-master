# Nexus RAG Platform

## Quick start (unzipped repository)

**Windows:**

```powershell
.\setup.ps1
```

**macOS / Linux:**

```bash
bash setup.sh
```

Requires **Docker Desktop** and **Python 3.11+**. First run builds images locally (no registry). Environment variables are documented in `.env.example`.

## Developers

- Local dev (after setup): `.\run-docker-dev.ps1` or `make dev`
- SDK quickstart (Python, TypeScript, MCP): [docs/quickstart.md](docs/quickstart.md)
- Compose shortcuts: [Makefile](Makefile)
- Deploy checklist: [docs/runbooks/deploy-checklist.md](docs/runbooks/deploy-checklist.md)
- SonarQube: [docs/SONARQUBE_LOCAL.md](docs/SONARQUBE_LOCAL.md)
- Retrieval benchmark: [docs/benchmarks/README.md](docs/benchmarks/README.md) (`make bench`, `make bench-gate`)
