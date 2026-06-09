#!/usr/bin/env bash
# Archive Chroma on-disk data and upload to object storage.
# Filesystem backup (Chroma cookbook) — quiesce Chroma for a consistent snapshot when possible.
set -euo pipefail

CHROMA_DATA_DIR="${CHROMA_DATA_DIR:-/chroma/chroma}"
EXPORT_DIR="${EXPORT_DIR:-/tmp/chroma-export}"
ORG_ID="${CHROMA_BACKUP_ORG_ID:-platform}"
BUCKET="${CHROMA_BACKUP_BUCKET:-smartd-backups}"
PREFIX="${CHROMA_BACKUP_PREFIX:-chroma}"
CHROMA_BACKUP_QUIESCE="${CHROMA_BACKUP_QUIESCE:-0}"
NAMESPACE="${NAMESPACE:-default}"
CHROMA_STATEFULSET="${CHROMA_STATEFULSET:-chroma}"
DATE_STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
ARCHIVE_NAME="chroma-${DATE_STAMP}.tar.gz"
ARCHIVE_PATH="${EXPORT_DIR}/${ARCHIVE_NAME}"
S3_URI="s3://${BUCKET}/${PREFIX}/${ORG_ID}/${DATE_STAMP}/${ARCHIVE_NAME}"

_ensure_kubectl() {
  if command -v kubectl >/dev/null 2>&1; then
    return
  fi
  if ! command -v curl >/dev/null 2>&1; then
    echo "kubectl not found and curl unavailable; cannot quiesce Chroma." >&2
    return 1
  fi
  local version
  version="$(curl -fsSL https://dl.k8s.io/release/stable.txt)"
  curl -fsSL "https://dl.k8s.io/release/${version}/bin/linux/amd64/kubectl" -o /tmp/kubectl
  chmod +x /tmp/kubectl
  export PATH="/tmp:${PATH}"
}

_quiesce_chroma() {
  if [[ "${CHROMA_BACKUP_QUIESCE}" != "1" ]]; then
    return
  fi
  if [[ -z "${KUBERNETES_SERVICE_HOST:-}" ]]; then
    echo "CHROMA_BACKUP_QUIESCE=1 but not running in Kubernetes; stop Chroma manually." >&2
    exit 1
  fi
  _ensure_kubectl
  echo "Scaling ${CHROMA_STATEFULSET} to 0 in namespace ${NAMESPACE}..."
  kubectl -n "${NAMESPACE}" scale "statefulset/${CHROMA_STATEFULSET}" --replicas=0
  kubectl -n "${NAMESPACE}" wait --for=delete pod -l app=chroma --timeout=180s || true
}

_resume_chroma() {
  if [[ "${CHROMA_BACKUP_QUIESCE}" != "1" || -z "${KUBERNETES_SERVICE_HOST:-}" ]]; then
    return
  fi
  echo "Scaling ${CHROMA_STATEFULSET} back to 1..."
  kubectl -n "${NAMESPACE}" scale "statefulset/${CHROMA_STATEFULSET}" --replicas=1
}

_upload_s3() {
  local src="$1"
  local dest="$2"
  if command -v aws >/dev/null 2>&1; then
    aws s3 cp "${src}" "${dest}"
    return
  fi
  python - "$src" "$dest" <<'PY'
import os
import sys

try:
    import boto3
except ImportError as exc:
    raise SystemExit("aws CLI or boto3 required for Chroma backup upload") from exc

src, dest = sys.argv[1], sys.argv[2]
if not dest.startswith("s3://"):
    raise SystemExit(f"Expected s3:// URI, got {dest}")
path = dest[5:]
bucket, _, key = path.partition("/")
endpoint = os.getenv("AWS_ENDPOINT_URL", "").strip() or os.getenv("S3_ENDPOINT_URL", "").strip()
client = boto3.client("s3", endpoint_url=endpoint or None)
with open(src, "rb") as handle:
    client.upload_fileobj(handle, bucket, key)
print(f"Uploaded {dest}")
PY
}

if [[ ! -d "${CHROMA_DATA_DIR}" ]]; then
  echo "Chroma data directory not found: ${CHROMA_DATA_DIR}" >&2
  exit 1
fi

mkdir -p "${EXPORT_DIR}"
trap '_resume_chroma' EXIT

_quiesce_chroma

parent_dir="$(dirname "${CHROMA_DATA_DIR}")"
base_name="$(basename "${CHROMA_DATA_DIR}")"
echo "Creating archive ${ARCHIVE_PATH} from ${CHROMA_DATA_DIR}..."
tar -C "${parent_dir}" -czf "${ARCHIVE_PATH}" "${base_name}"

echo "Uploading to ${S3_URI}..."
_upload_s3 "${ARCHIVE_PATH}" "${S3_URI}"

manifest="${EXPORT_DIR}/manifest-${DATE_STAMP}.json"
cat > "${manifest}" <<EOF
{"org_id":"${ORG_ID}","timestamp":"${DATE_STAMP}","archive":"${ARCHIVE_NAME}","s3_uri":"${S3_URI}"}
EOF
_upload_s3 "${manifest}" "s3://${BUCKET}/${PREFIX}/${ORG_ID}/${DATE_STAMP}/manifest.json"

echo "Chroma backup complete: ${S3_URI}"
