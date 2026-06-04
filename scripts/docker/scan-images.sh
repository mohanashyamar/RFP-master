#!/usr/bin/env bash
# Scan SmartD images with Trivy. Fails on fixable HIGH/CRITICAL.
#
# Usage:
#   ./scripts/docker/scan-images.sh              # scan both images
#   ./scripts/docker/scan-images.sh --include-low # include MEDIUM/LOW too
#   TAG=release-123 ./scripts/docker/scan-images.sh
#
# Called automatically by the git pre-push hook (.githooks/pre-push).

set -euo pipefail

TAG="${TAG:-local}"
SEVERITY="HIGH,CRITICAL"
EXTRA_FLAGS="--ignore-unfixed"

while [[ $# -gt 0 ]]; do
  case $1 in
    --include-low) SEVERITY="UNKNOWN,LOW,MEDIUM,HIGH,CRITICAL" ;;
    --no-ignore-unfixed) EXTRA_FLAGS="" ;;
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
  "smartd-model-server:${TAG}"
)

FAILED=0
for image in "${IMAGES[@]}"; do
  echo ""
  echo "=== $image ==="
  if ! trivy image --scanners vuln --severity "$SEVERITY" $EXTRA_FLAGS "$image"; then
    FAILED=1
  fi
done

if [[ $FAILED -ne 0 ]]; then
  echo ""
  echo "Trivy found fixable vulnerabilities. Fix them or run with --no-ignore-unfixed to review all."
  exit 1
fi

echo ""
echo "Scan complete — no fixable HIGH/CRITICAL vulnerabilities found."
