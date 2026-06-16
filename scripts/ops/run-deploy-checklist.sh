#!/usr/bin/env bash
# Run the full deploy checklist (migrations, k8s prep, optional cluster apply).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

SKIP_DOCKER=0
SKIP_KUBERNETES=0
TENANT_ORG_ID="${TENANT_ORG_ID:-acme}"
TENANT_TIER="${TENANT_TIER:-growth}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --skip-docker) SKIP_DOCKER=1; shift ;;
    --skip-kubernetes) SKIP_KUBERNETES=1; shift ;;
    --tenant-org-id) TENANT_ORG_ID="$2"; shift 2 ;;
    --tenant-tier) TENANT_TIER="$2"; shift 2 ;;
    *) echo "Unknown arg: $1" >&2; exit 1 ;;
  esac
done

step() { echo ""; echo "==> $*"; }

step "Refresh k8s identity secret file"
bash scripts/k8s/create-identity-secret.sh

if [[ "$SKIP_DOCKER" != "1" ]]; then
  step "Start Postgres (RaaS overlay + localhost port)"
  make -s sync-env-dev 2>/dev/null || true
  docker compose --env-file versions.env $(test -f .env && echo --env-file .env) \
    -f docker-compose.yml -f docker-compose.raas.yml -f docker-compose.migrate.yml --profile pgvector up -d postgres

  step "Wait for Postgres readiness"
  for _ in $(seq 1 30); do
    if docker compose --env-file versions.env $(test -f .env && echo --env-file .env) \
      -f docker-compose.yml -f docker-compose.raas.yml -f docker-compose.migrate.yml --profile pgvector \
      exec -T postgres pg_isready -U smartd >/dev/null 2>&1; then
      break
    fi
    sleep 3
  done

  step "Alembic upgrade (management + pgvector via host Python)"
  python scripts/ops/run_local_migrations.py

  step "Verify management schema"
  tables=$(docker compose --env-file versions.env $(test -f .env && echo --env-file .env) \
    -f docker-compose.yml -f docker-compose.raas.yml -f docker-compose.migrate.yml --profile pgvector \
    exec -T postgres psql -U smartd -d smartd -tAc \
    "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1;")
  echo "$tables"
  for required in organizations data_audit_log api_key_orgs kb_chunks org_prompt_config org_collection_prompts; do
    if ! echo "$tables" | grep -q "$required"; then
      echo "Expected table '$required' not found after migration" >&2
      exit 1
    fi
  done
  echo "Required management and vector tables present."

  step "Alembic management version (expect >= 028)"
  mgmt_version=$(docker compose --env-file versions.env $(test -f .env && echo --env-file .env) \
    -f docker-compose.yml -f docker-compose.raas.yml -f docker-compose.migrate.yml --profile pgvector \
    exec -T postgres psql -U smartd -d smartd -tAc "SELECT version_num FROM alembic_version LIMIT 1;")
  mgmt_version=$(echo "$mgmt_version" | tr -d '[:space:]')
  echo "Management alembic version: $mgmt_version"
  if ! [[ "$mgmt_version" =~ ^[0-9]+$ ]] || [[ "$mgmt_version" -lt 28 ]]; then
    echo "Expected alembic management version >= 028, got '$mgmt_version'" >&2
    exit 1
  fi
else
  echo "Skipping Docker/migrations (--skip-docker)."
fi

if [[ "$SKIP_KUBERNETES" != "1" ]]; then
  if ! kubectl cluster-info --request-timeout=5s >/dev/null 2>&1; then
    echo "WARNING: No Kubernetes cluster reachable. Skipping k8s-apply and tenant provisioning."
  else
    step "Apply platform manifests"
    make k8s-apply
    kubectl get pods
    kubectl get hpa 2>/dev/null || true
    ORG_ID="$TENANT_ORG_ID" TIER="$TENANT_TIER" K8S_SECRET_KUBECTL_APPLY=1 bash scripts/k8s/provision-tenant.sh
    kubectl get namespaces -l smartd.io/tier
    kubectl describe resourcequota tenant-quota -n "smartd-tenant-${TENANT_ORG_ID}" 2>/dev/null || true
  fi
else
  echo "Skipping Kubernetes (--skip-kubernetes)."
fi

step "Deploy checklist finished"
