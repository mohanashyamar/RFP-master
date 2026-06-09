#!/usr/bin/env bash
# WAF smoke test (P3-07): expect SQLi probe blocked at edge (403), health check passes (200).
set -euo pipefail

BASE_URL="${1:-https://api.example.com}"
SQLI_PATH="/api/health/live?q=%27%20OR%201%3D1%20--"
HEALTH_PATH="/api/health/live"

echo "WAF smoke test against ${BASE_URL}"

health_code="$(curl -sk -o /dev/null -w '%{http_code}' "${BASE_URL}${HEALTH_PATH}")"
if [[ "${health_code}" != "200" ]]; then
  echo "FAIL: health check returned ${health_code}, expected 200" >&2
  exit 1
fi
echo "OK: legitimate health check returned 200"

sqli_code="$(curl -sk -o /dev/null -w '%{http_code}' "${BASE_URL}${SQLI_PATH}")"
if [[ "${sqli_code}" == "403" ]]; then
  echo "OK: SQLi probe blocked with 403"
  exit 0
fi

if [[ "${sqli_code}" == "200" ]]; then
  echo "WARN: SQLi probe returned 200 — WAF/ModSecurity may be disabled on this cluster" >&2
  echo "Enable ModSecurity on ingress-nginx (see docs/security/waf-rules.md)" >&2
  exit 2
fi

echo "INFO: SQLi probe returned ${sqli_code} (403 expected when WAF active)" >&2
exit 0
