#!/usr/bin/env bash
# Wait for docker compose api + mcp-gateway health (run from repo root).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

MCP_URL="${SMOKE_MCP_URL:-http://127.0.0.1:8081/health}"
TIMEOUT_SEC="${SMOKE_TIMEOUT_SEC:-300}"

wait_url() {
  local url="$1"
  local label="$2"
  local elapsed=0
  while [ "$elapsed" -lt "$TIMEOUT_SEC" ]; do
    if curl -fsS "$url" >/dev/null 2>&1; then
      echo "OK $label"
      return 0
    fi
    sleep 5
    elapsed=$((elapsed + 5))
  done
  echo "TIMEOUT waiting for $label at $url" >&2
  return 1
}

wait_api_in_container() {
  local elapsed=0
  while [ "$elapsed" -lt "$TIMEOUT_SEC" ]; do
    if docker compose exec -T api curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
      echo "OK api (in container)"
      return 0
    fi
    sleep 5
    elapsed=$((elapsed + 5))
  done
  echo "TIMEOUT waiting for api inside compose network" >&2
  return 1
}

echo "Waiting for API health (compose exec)"
wait_api_in_container

echo "Waiting for MCP gateway health: $MCP_URL"
wait_url "$MCP_URL" "mcp-gateway"

echo "Compose smoke passed."
