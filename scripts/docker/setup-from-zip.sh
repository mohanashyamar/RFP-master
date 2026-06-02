#!/usr/bin/env bash
# One-command setup from an unzipped repo: env, build images, start dev stack.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

NO_BROWSER=0
TIMEOUT_SEC=1200
STOP=0
CLEAN=0
SKIP_BUILD=0
INCLUDE_JINA=0

usage() {
  echo "Usage: $0 [--no-browser] [--timeout SEC] [--stop] [--clean] [--skip-build] [--include-jina]"
  exit 1
}

while [ $# -gt 0 ]; do
  case "$1" in
    --no-browser) NO_BROWSER=1 ;;
    --timeout) TIMEOUT_SEC="${2:?}"; shift ;;
    --stop) STOP=1 ;;
    --clean) CLEAN=1 ;;
    --skip-build) SKIP_BUILD=1 ;;
    --include-jina) INCLUDE_JINA=1 ;;
    -h|--help) usage ;;
    *) echo "Unknown option: $1" >&2; usage ;;
  esac
  shift
done

compose_args=(-f docker-compose.yml -f docker-compose.raas.yml -f docker-compose.dev.yml)
profile_args=()
if [ "$INCLUDE_JINA" -eq 1 ]; then
  profile_args=(--profile model-jina)
fi

env_files=()
[ -f .env ] && env_files+=(--env-file .env)
[ -f .env.local ] && env_files+=(--env-file .env.local)

teardown() {
  local with_volumes="${1:-0}"
  local down_args=(down --remove-orphans)
  [ "$with_volumes" -eq 1 ] && down_args+=(-v)
  docker compose "${compose_args[@]}" "${env_files[@]}" "${down_args[@]}"
}

if [ "$STOP" -eq 1 ]; then
  teardown 0
  echo "Stack stopped."
  exit 0
fi

if [ "$CLEAN" -eq 1 ]; then
  read -r -p "Remove containers and ALL named volumes (Chroma, postgres)? [y/N] " confirm
  if [[ "$confirm" =~ ^[yY]$ ]]; then
    teardown 1
    echo "Stack stopped and volumes removed."
  else
    echo "Cancelled."
  fi
  exit 0
fi

echo "SmartD setup from ZIP (local build, no registry)."
echo "Prerequisites: Docker running, Python 3.11+, ~16-24 GB RAM recommended."
echo "First run: 20-45 minutes (image build + optional model download)."
echo ""

if ! command -v docker >/dev/null 2>&1; then
  echo "docker not found" >&2
  exit 1
fi
docker compose version >/dev/null
docker info >/dev/null

if ! command -v python3 >/dev/null 2>&1; then
  if ! command -v python >/dev/null 2>&1; then
    echo "Python 3.11+ required" >&2
    exit 1
  fi
  PYTHON=python
else
  PYTHON=python3
fi

"$PYTHON" -c "import sys; assert sys.version_info >= (3, 11)" 2>/dev/null || {
  echo "Python 3.11+ required" >&2
  exit 1
}

echo "Installing minimal Python dependency (python-dotenv)..."
"$PYTHON" -m pip install --upgrade pip --quiet
"$PYTHON" -m pip install "python-dotenv>=1.2" --quiet

echo "Syncing compose defaults into .env..."
"$PYTHON" scripts/sync_env.py --profile dev --create --merge-missing
"$PYTHON" scripts/sync_env.py --profile dev --check

echo "Resolving dev stack ports and URLs..."
"$PYTHON" scripts/dev_stack_preflight.py --for-compose-up

if [ -d .data/model-server-bge-hf ] && find .data/model-server-bge-hf -type d -name hub 2>/dev/null | grep -q .; then
  echo "Model-server HF cache present at .data/model-server-bge-hf."
else
  echo "First model-server start will download weights into .data/model-server-bge-hf (one-time; large download)."
fi

services=(api mcp-gateway ingest-worker model-server-bge)
if [ "$INCLUDE_JINA" -eq 1 ]; then
  services+=(model-server-jina)
fi

if [ "$SKIP_BUILD" -eq 0 ]; then
  echo "Building images (${services[*]})..."
  docker compose "${compose_args[@]}" "${profile_args[@]}" "${env_files[@]}" build "${services[@]}"
fi

echo "Starting dev stack..."
docker compose "${compose_args[@]}" "${profile_args[@]}" "${env_files[@]}" up -d --build --wait --wait-timeout "$TIMEOUT_SEC"

# shellcheck source=/dev/null
set -a
[ -f .env ] && source .env
[ -f .env.local ] && source .env
set +a

UI_URL="${SMARTD_PUBLIC_UI_URL:-http://localhost:${SMARTD_HTTP_PORT:-8080}}"
echo ""
echo "Stack is ready."
"$PYTHON" -c "
import sys
sys.path.insert(0, 'src')
from local_rag.runtime.public_urls import format_stack_summary_lines
for line in format_stack_summary_lines():
    print(line)
"
echo ""
echo "Stop: bash setup.sh --stop"
if [ "$NO_BROWSER" -eq 0 ]; then
  if command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$UI_URL" >/dev/null 2>&1 || true
  elif command -v open >/dev/null 2>&1; then
    open "$UI_URL" || true
  fi
fi
