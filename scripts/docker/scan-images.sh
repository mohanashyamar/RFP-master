#!/usr/bin/env bash
# Scan SmartD images with Trivy. Full scan for HIGH/CRITICAL (no --ignore-unfixed).
#
# Usage:
#   ./scripts/docker/scan-images.sh              # scan both images
#   ./scripts/docker/scan-images.sh --include-low # include MEDIUM/LOW too
#   TAG=release-123 ./scripts/docker/scan-images.sh
#
# Called automatically by the git pre-push hook (.githooks/pre-push).

set -euo pipefail

ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
TRIVY_IGNORE="${ROOT}/.trivyignore"

TAG="${TAG:-local}"
SEVERITY="HIGH,CRITICAL"
EXTRA_FLAGS="--ignorefile ${TRIVY_IGNORE}"

while [[ $# -gt 0 ]]; do
  case $1 in
    --include-low) SEVERITY="UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL" ;;
  esac
  shift
done

if ! command -v trivy &>/dev/null; then
  echo "Trivy not installed. Install: https://aquasecurity.github.io/trivy/latest/getting-started/installation/"
  echo "Skipping image scan."
  exit 0
fi

IMAGES=(
  "smartd-api-cpu:${TAG}"
  "smartd-embed-server:${TAG}"
  "smartd-rerank-server:${TAG}"
  "smartd-ui:${TAG}"
)

FAILED=0
for image in "${IMAGES[@]}"; do
  echo ""
  echo "=== $image ==="
  if [[ "$image" == *embed-server* || "$image" == *rerank-server* ]]; then
    TIMEOUT="45m"
  else
    TIMEOUT="15m"
  fi
  if ! trivy image --scanners vuln --severity "$SEVERITY" --timeout "$TIMEOUT" $EXTRA_FLAGS "$image"; then
    FAILED=1
  fi
done

if [[ $FAILED -ne 0 ]]; then
  echo ""
  echo "Trivy scan failed (HIGH/CRITICAL findings or scan timeout). Retry after rebuild, or increase --timeout for large images."
  exit 1
fi

echo ""
echo "Scan complete — no HIGH/CRITICAL vulnerabilities found."
