# Testing

## Default pytest run (no live services)

From the repository root, with the project virtualenv:

```bash
env -u DATABASE_URL -u DATABASE_URL_ADMIN -u PROJECT_STORE -u PGVECTOR_DSN \
  -u CHROMA_HOST -u CHROMA_PORT -u QDRANT_URL -u REDIS_URL \
  -u JWT_SECRET_KEY -u TRIAL_LOGIN_ENABLED -u EMBEDDING_SERVER_URL \
  ACTIVE_VECTOR_BACKEND=chroma \
  .venv/bin/pytest -q
```

Unit tests mock Postgres, Chroma, Redis, and the embedding server. Live checks are marked and skip with a reason when the dependency is absent:

- `postgres`: `tests/test_rls_tenant_isolation.py::test_live_rls_user_org_grants_adversarial` and `tests/test_ingest_phase_b.py::test_register_ingested_document_round_trip`
- `kubectl`: `tests/test_k8s_identity_manifests.py::test_kustomize_build_with_generated_secret`

Chroma HTTP and the embedding server are mocked in the default suite. The `chroma` and `embedding` markers are reserved for tests that need those processes.

## Full suite with services

Start the RaaS stack, then run pytest with the service environment loaded:

```bash
make dev
# wait until Chroma, Postgres, Redis, and the model server are healthy
set -a
source .env
set +a
.venv/bin/pytest -q
```

Useful markers:

```bash
.venv/bin/pytest -q -m chroma
.venv/bin/pytest -q -m postgres
.venv/bin/pytest -q -m "not chroma and not postgres and not embedding and not kubectl"
```

`kubectl` tests skip when the CLI is not installed.

## UI tests

```bash
cd ui
npm ci
npm test
```

`npm test` runs Vitest with Testing Library, then the existing Node tests.

## Coverage

The default pytest configuration writes `coverage.xml` and `pytest-report.xml`.
