#!/usr/bin/env bash
# Download a Chroma filesystem backup and restore into the data directory.
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <s3-uri-or-local-archive> [chroma-data-dir]" >&2
  echo "Example: $0 s3://smartd-backups/chroma/platform/20260609T020000Z/chroma-20260609T020000Z.tar.gz" >&2
  exit 1
fi

SOURCE="$1"
CHROMA_DATA_DIR="${2:-${CHROMA_DATA_DIR:-/chroma/chroma}}"
WORK_DIR="${RESTORE_WORK_DIR:-/tmp/chroma-restore}"
CHROMA_BACKUP_QUIESCE="${CHROMA_BACKUP_QUIESCE:-1}"
NAMESPACE="${NAMESPACE:-default}"
CHROMA_STATEFULSET="${CHROMA_STATEFULSET:-chroma}"

_ensure_kubectl() {
  if command -v kubectl >/dev/null 2>&1; then
    return
  fi
  if ! command -v curl >/dev/null 2>&1; then
    echo "kubectl not found; stop Chroma manually before restore." >&2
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
    echo "Stop the Chroma container/process before restoring." >&2
    exit 1
  fi
  _ensure_kubectl
  kubectl -n "${NAMESPACE}" scale "statefulset/${CHROMA_STATEFULSET}" --replicas=0
  kubectl -n "${NAMESPACE}" wait --for=delete pod -l app=chroma --timeout=180s || true
}

_resume_chroma() {
  if [[ "${CHROMA_BACKUP_QUIESCE}" != "1" || -z "${KUBERNETES_SERVICE_HOST:-}" ]]; then
    return
  fi
  kubectl -n "${NAMESPACE}" scale "statefulset/${CHROMA_STATEFULSET}" --replicas=1
}

_download() {
  local src="$1"
  local dest="$2"
  if [[ -f "${src}" ]]; then
    cp "${src}" "${dest}"
    return
  fi
  if [[ "${src}" != s3://* ]]; then
    echo "Source must be a local file or s3:// URI: ${src}" >&2
    exit 1
  fi
  if command -v aws >/dev/null 2>&1; then
    aws s3 cp "${src}" "${dest}"
    return
  fi
  python - "$uri" "$dest" <<'PY'
import os
import sys

try:
    import boto3
except ImportError as exc:
    raise SystemExit("aws CLI or boto3 required for Chroma restore download") from exc

uri, dest = sys.argv[1], sys.argv[2]
path = uri[5:]
bucket, _, key = path.partition("/")
endpoint = os.getenv("AWS_ENDPOINT_URL", "").strip() or os.getenv("S3_ENDPOINT_URL", "").strip()
client = boto3.client("s3", endpoint_url=endpoint or None)
with open(dest, "wb") as handle:
    client.download_fileobj(bucket, key, handle)
print(f"Downloaded {uri} -> {dest}")
PY
}

mkdir -p "${WORK_DIR}"
trap '_resume_chroma' EXIT

_quiesce_chroma

ARCHIVE="${WORK_DIR}/restore.tar.gz"
echo "Fetching backup ${SOURCE}..."
_download "${SOURCE}" "${ARCHIVE}"

parent_dir="$(dirname "${CHROMA_DATA_DIR}")"
base_name="$(basename "${CHROMA_DATA_DIR}")"
mkdir -p "${parent_dir}"

if [[ -d "${CHROMA_DATA_DIR}" ]]; then
  backup_name="${CHROMA_DATA_DIR}.pre-restore.$(date -u +%Y%m%dT%H%M%SZ)"
  echo "Moving existing data to ${backup_name}"
  mv "${CHROMA_DATA_DIR}" "${backup_name}"
fi

echo "Extracting archive into ${parent_dir}..."
tar -C "${parent_dir}" -xzf "${ARCHIVE}"

if [[ ! -d "${CHROMA_DATA_DIR}" ]]; then
  echo "Restore failed: ${CHROMA_DATA_DIR} not present after extract." >&2
  exit 1
fi

echo "Chroma restore complete. Data at ${CHROMA_DATA_DIR}"
