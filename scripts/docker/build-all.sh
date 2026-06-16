#!/usr/bin/env bash
# Build all SmartD Docker images for prod/share (RaaS compose). Run from repo root.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

INCLUDE_JINA=0
SKIP_UI=0
DUAL_TAG_API=0
REGISTRY=""
TAG="local"
SKIP_SYNC_ENV=0
PUSH=0
UP=0

usage() {
  echo "Usage: $0 [--include-jina] [--skip-ui] [--dual-tag-api] [--registry NS] [--tag TAG] [--push] [--skip-sync-env] [--up]"
  exit 1
}

while [ $# -gt 0 ]; do
  case "$1" in
    --include-jina) INCLUDE_JINA=1 ;;
    --skip-ui) SKIP_UI=1 ;;
    --dual-tag-api) DUAL_TAG_API=1 ;;
    --registry) REGISTRY="${2:?}"; shift ;;
    --tag) TAG="${2:?}"; shift ;;
    --push) PUSH=1 ;;
    --skip-sync-env) SKIP_SYNC_ENV=1 ;;
    --up) UP=1 ;;
    -h|--help) usage ;;
    *) echo "Unknown option: $1" >&2; usage ;;
  esac
  shift
done

compose_args=(-f docker-compose.yml -f docker-compose.raas.yml)
if [ "$INCLUDE_JINA" -eq 1 ]; then
  compose_args+=(--profile model-jina)
fi

env_files=(--env-file versions.env)
[ -f .env ] && env_files+=(--env-file .env)
[ -f .env.local ] && env_files+=(--env-file .env.local)

services=(api bge)
[ "$SKIP_UI" -eq 0 ] && services+=(ui)
[ "$INCLUDE_JINA" -eq 1 ] && services+=(model-server-jina)

if ! command -v docker >/dev/null 2>&1; then
  echo "docker not found" >&2
  exit 1
fi
docker info >/dev/null

if [ "$SKIP_SYNC_ENV" -eq 0 ]; then
  echo "Syncing prod env defaults..."
  python scripts/sync_env.py --profile prod --create --merge-missing
fi

echo "Building: ${services[*]}"
docker compose "${compose_args[@]}" "${env_files[@]}" build "${services[@]}"

if [ "$DUAL_TAG_API" -eq 1 ]; then
  docker tag "smartd-api-cpu:${TAG}" "smartd-api:${TAG}"
  echo "Tagged smartd-api:${TAG} <- smartd-api-cpu:${TAG}"
fi

publish_image() {
  local local_name="$1"
  local remote_name="$2"
  local local_ref="${local_name}:${TAG}"
  local remote_ref="${REGISTRY}/${remote_name}:${TAG}"
  if ! docker image inspect "$local_ref" >/dev/null 2>&1; then
    echo "Skip publish (not built): $local_ref"
    return 0
  fi
  docker tag "$local_ref" "$remote_ref"
  echo "Tagged $remote_ref"
  if [ "$PUSH" -eq 1 ]; then
    docker push "$remote_ref"
    echo "Pushed $remote_ref"
  fi
}

if [ -n "$REGISTRY" ]; then
  if [ "$PUSH" -eq 1 ] && [ -z "${DOCKERHUB_TOKEN:-}" ]; then
    echo "Push requested — ensure docker login succeeded or set DOCKERHUB_TOKEN."
  fi
  publish_image smartd-api-cpu smartd-api-cpu
  if [ "$DUAL_TAG_API" -eq 1 ]; then
    publish_image smartd-api smartd-api
  fi
  if [ "$SKIP_UI" -eq 0 ]; then
    publish_image smartd-ui smartd-ui
  fi
  publish_image smartd-bge smartd-bge
  if [ "$INCLUDE_JINA" -eq 1 ]; then
    publish_image smartd-jina smartd-jina
  fi
fi

if [ "$UP" -eq 1 ]; then
  up_services=(api mcp-gateway ingest-worker bge)
  [ "$SKIP_UI" -eq 0 ] && up_services+=(ui)
  [ "$INCLUDE_JINA" -eq 1 ] && up_services+=(model-server-jina)
  echo "Recreating: ${up_services[*]}"
  docker compose "${compose_args[@]}" "${env_files[@]}" up -d --force-recreate "${up_services[@]}"
else
  echo ""
  echo "Images built. Run with --up to recreate containers, or use 'make dev' for hot-reload."
fi

echo ""
echo "Built images:"
docker images --format '{{.Repository}}:{{.Tag}}' | grep '^smartd-' || true
