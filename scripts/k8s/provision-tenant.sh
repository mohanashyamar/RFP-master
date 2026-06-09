#!/usr/bin/env bash
# Provision a tenant namespace with ResourceQuota, LimitRange, and scoped ingest worker.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
export ROOT
ORG_ID="${ORG_ID:?ORG_ID is required}"
TIER="${TIER:-starter}"
PLATFORM_NS="${PLATFORM_NAMESPACE:-default}"
DRY_RUN="${DRY_RUN:-0}"

eval "$(python - <<'PY'
import os
import sys

sys.path.insert(0, os.path.join(os.environ["ROOT"], "src"))
from local_rag.runtime.tenant_namespace import (
    normalize_tenant_tier,
    org_ingest_queue_key,
    tenant_k8s_namespace,
)

org_id = os.environ["ORG_ID"]
tier = normalize_tenant_tier(os.environ.get("TIER", "starter"))
tenant_ns = tenant_k8s_namespace(org_id)
queue_key = org_ingest_queue_key(org_id)
chroma_host = (
    "chroma"
    if tier != "enterprise"
    else f"chroma.{tenant_ns}.svc.cluster.local"
)
print(f'export TENANT_NS="{tenant_ns}"')
print(f'export ORG_QUEUE_KEY="{queue_key}"')
print(f'export CHROMA_HOST="{chroma_host}"')
print(f'export TIER="{tier}"')
PY
)"

export ORG_ID PLATFORM_NS ORG_QUEUE_KEY CHROMA_HOST TENANT_NS

TIER_DIR="${ROOT}/k8s/tenant/tiers/${TIER}"
TEMPLATE_DIR="${ROOT}/k8s/tenant/templates"

if [[ ! -d "$TIER_DIR" ]]; then
  echo "Unknown tier directory: ${TIER_DIR}" >&2
  exit 1
fi

echo "Provisioning tenant namespace=${TENANT_NS} org=${ORG_ID} tier=${TIER}"

render_template() {
  local src="$1"
  local dest="$2"
  python - <<PY
import os
from pathlib import Path

mapping = {
    "ORG_ID": os.environ["ORG_ID"],
    "PLATFORM_NS": os.environ["PLATFORM_NS"],
    "ORG_QUEUE_KEY": os.environ["ORG_QUEUE_KEY"],
    "CHROMA_HOST": os.environ["CHROMA_HOST"],
    "TENANT_NS": os.environ["TENANT_NS"],
}
text = Path(${src@Q}).read_text(encoding="utf-8")
for key, value in mapping.items():
    text = text.replace(f"\${{{key}}}", value)
Path(${dest@Q}).write_text(text, encoding="utf-8")
PY
}

apply_or_print() {
  if [[ "$DRY_RUN" == "1" ]]; then
    cat "$1"
    echo "---"
  else
    kubectl apply -n "$TENANT_NS" -f "$1"
  fi
}

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

NS_MANIFEST="${TMP}/namespace.yaml"
cat > "$NS_MANIFEST" <<EOF
apiVersion: v1
kind: Namespace
metadata:
  name: ${TENANT_NS}
  labels:
    smartd.io/org-id: "${ORG_ID}"
    smartd.io/tier: "${TIER}"
EOF

if [[ "$DRY_RUN" == "1" ]]; then
  cat "$NS_MANIFEST"
  echo "---"
else
  kubectl apply -f "$NS_MANIFEST"
fi

apply_or_print "${TIER_DIR}/resourcequota.yaml"
apply_or_print "${TIER_DIR}/limitrange.yaml"

render_template "${TEMPLATE_DIR}/networkpolicy.yaml.tpl" "${TMP}/networkpolicy.yaml"
apply_or_print "${TMP}/networkpolicy.yaml"

if [[ "$DRY_RUN" != "1" ]]; then
  if ! kubectl get secret smartd-identity -n "$PLATFORM_NS" >/dev/null 2>&1; then
    echo "Missing secret smartd-identity in namespace ${PLATFORM_NS}. Run 'make k8s-apply' first." >&2
    exit 1
  fi
  kubectl get secret smartd-identity -n "$PLATFORM_NS" -o yaml \
    | sed "s/namespace: ${PLATFORM_NS}/namespace: ${TENANT_NS}/" \
    | grep -v '^\s*resourceVersion:' \
    | grep -v '^\s*uid:' \
    | grep -v '^\s*creationTimestamp:' \
    | kubectl apply -f -
fi

render_template "${TEMPLATE_DIR}/bm25-configmap.yaml.tpl" "${TMP}/bm25-configmap.yaml"
apply_or_print "${TMP}/bm25-configmap.yaml"

if [[ "$TIER" == "enterprise" ]]; then
  render_template "${TEMPLATE_DIR}/chroma-statefulset.yaml.tpl" "${TMP}/chroma-statefulset.yaml"
  apply_or_print "${TMP}/chroma-statefulset.yaml"
fi

render_template "${TEMPLATE_DIR}/ingest-worker-deployment.yaml.tpl" "${TMP}/ingest-worker-deployment.yaml"
render_template "${TEMPLATE_DIR}/ingest-worker-scaledobject.yaml.tpl" "${TMP}/ingest-worker-scaledobject.yaml"
apply_or_print "${TMP}/ingest-worker-deployment.yaml"
apply_or_print "${TMP}/ingest-worker-scaledobject.yaml"

echo "Tenant ${ORG_ID} provisioned in namespace ${TENANT_NS} (tier=${TIER})."
