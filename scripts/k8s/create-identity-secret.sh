#!/usr/bin/env bash
# Create or update the smartd-identity Secret in the current kubectl context.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
ENV_FILE="${ROOT}/.env"
NAMESPACE="${1:-default}"
DRY_RUN="${DRY_RUN:-0}"

get_env() {
  local key="$1"
  if [[ ! -f "$ENV_FILE" ]]; then
    echo ""
    return
  fi
  grep -E "^${key}=" "$ENV_FILE" | head -n1 | cut -d= -f2- | sed 's/^["'\'']//;s/["'\'']$//'
}

POSTGRES_USER="$(get_env POSTGRES_USER)"
POSTGRES_USER="${POSTGRES_USER:-smartd}"
POSTGRES_DB="$(get_env POSTGRES_DB)"
POSTGRES_DB="${POSTGRES_DB:-smartd}"
POSTGRES_PASSWORD="$(get_env POSTGRES_PASSWORD)"
if [[ -z "$POSTGRES_PASSWORD" ]]; then
  POSTGRES_PASSWORD="$(openssl rand -base64 24)"
  echo "Generated POSTGRES_PASSWORD (not in .env)."
fi
JWT_SECRET_KEY="$(get_env JWT_SECRET_KEY)"
if [[ -z "$JWT_SECRET_KEY" ]]; then
  JWT_SECRET_KEY="$(openssl rand -base64 48)"
  echo "Generated JWT_SECRET_KEY (not in .env)."
fi
DATABASE_URL="$(get_env DATABASE_URL)"
if [[ -z "$DATABASE_URL" ]]; then
  ENCODED="$(python -c "import urllib.parse; print(urllib.parse.quote_plus('${POSTGRES_PASSWORD}'))")"
  DATABASE_URL="postgresql://${POSTGRES_USER}:${ENCODED}@postgres:5432/${POSTGRES_DB}"
fi
PGVECTOR_DSN="$(get_env PGVECTOR_DSN)"
PGVECTOR_DSN="${PGVECTOR_DSN:-$DATABASE_URL}"
SMARTD_API_KEYS="$(get_env SMARTD_API_KEYS)"
# Optional: imported to Postgres on API startup when set (local/docker bootstrap).

SECRET_ENV="${ROOT}/k8s/identity.secret.env"
mkdir -p "$(dirname "$SECRET_ENV")"
cat > "$SECRET_ENV" <<EOF
JWT_SECRET_KEY=${JWT_SECRET_KEY}
DATABASE_URL=${DATABASE_URL}
PGVECTOR_DSN=${PGVECTOR_DSN}
POSTGRES_USER=${POSTGRES_USER}
POSTGRES_PASSWORD=${POSTGRES_PASSWORD}
POSTGRES_DB=${POSTGRES_DB}
EOF
if [[ -n "$SMARTD_API_KEYS" ]]; then
  echo "SMARTD_API_KEYS=${SMARTD_API_KEYS}" >> "$SECRET_ENV"
fi
chmod 600 "$SECRET_ENV"
echo "Wrote ${SECRET_ENV} (used by kustomize secretGenerator)."

ARGS=(
  create secret generic smartd-identity
  --namespace "$NAMESPACE"
  --from-literal="JWT_SECRET_KEY=${JWT_SECRET_KEY}"
  --from-literal="DATABASE_URL=${DATABASE_URL}"
  --from-literal="PGVECTOR_DSN=${PGVECTOR_DSN}"
  --from-literal="POSTGRES_USER=${POSTGRES_USER}"
  --from-literal="POSTGRES_PASSWORD=${POSTGRES_PASSWORD}"
  --from-literal="POSTGRES_DB=${POSTGRES_DB}"
)
if [[ -n "$SMARTD_API_KEYS" ]]; then
  ARGS+=(--from-literal="SMARTD_API_KEYS=${SMARTD_API_KEYS}")
fi
ARGS+=(
  --dry-run=client -o yaml
)

if [[ "$DRY_RUN" == "1" ]]; then
  kubectl "${ARGS[@]}"
  exit 0
fi

if [[ "${K8S_SECRET_KUBECTL_APPLY:-0}" == "1" ]]; then
  kubectl "${ARGS[@]}" | kubectl apply -f -
  echo "Applied secret smartd-identity in namespace ${NAMESPACE} (kubectl fallback)."
fi
