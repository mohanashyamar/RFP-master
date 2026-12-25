#!/usr/bin/env bash
# Environment-aware blue/green deploy with pre-switch checks, post-switch verification,
# automatic rollback, failed-tag memory, and dry-run support.
# Usage: env-deploy.sh --env staging|prod <sha12-tag> [--dry-run] [--source local|ecr]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib-env-deploy.sh
source "$SCRIPT_DIR/lib-env-deploy.sh"

ENV_NAME=""
TAG=""
DRY_RUN=0
SOURCE_MODE="local"

while [ $# -gt 0 ]; do
  case "$1" in
    --env) ENV_NAME="${2:?}"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    --source) SOURCE_MODE="${2:?}"; shift 2 ;;
    -*) echo "Unknown flag: $1" >&2; exit 2 ;;
    *) TAG="$1"; shift ;;
  esac
done

[ -n "$ENV_NAME" ] && [ -n "$TAG" ] || {
  echo "Usage: $0 --env staging|prod <sha12-tag> [--dry-run] [--source local|ecr]" >&2
  exit 2
}

init_env_paths "$ENV_NAME"

ACTIVE="$(active_slot)"
NEXT="$(other_slot)"
LIVE_TAG="$(cat "$STATE_DIR/active-tag")"

if [ "$LIVE_TAG" = "$TAG" ]; then
  log "tag $TAG is already live on $ACTIVE; no-op"
  exit 0
fi

if grep -qxF "$TAG" "$FAILED_TAGS_FILE"; then
  log "refusing to redeploy previously failed tag $TAG (remove from $FAILED_TAGS_FILE to override)"
  exit 3
fi

if [ "$DRY_RUN" -eq 1 ]; then
  log "DRY-RUN env=$DEPLOY_ENV project=$COMPOSE_PROJECT active=$ACTIVE($LIVE_TAG) -> next=$NEXT($TAG) source=$SOURCE_MODE edge=$EDGE_URL"
  exit 0
fi

if [ "$SOURCE_MODE" = "local" ]; then
  docker image inspect "rfp-local/rfp-api:$TAG" >/dev/null 2>&1 || { log "missing immutable image rfp-local/rfp-api:$TAG"; exit 4; }
  docker image inspect "rfp-local/rfp-ui:$TAG" >/dev/null 2>&1 || { log "missing immutable image rfp-local/rfp-ui:$TAG"; exit 4; }
fi

log "starting deploy tag=$TAG into inactive slot=$NEXT (live=$ACTIVE:$LIVE_TAG)"
set_slot_tag "$NEXT" "$TAG"

if [ "$NEXT" = "blue" ]; then
  dc_cmd up -d --no-deps api mcp-gateway ingest-worker ui
else
  dcg_cmd up -d --no-deps api-green mcp-gateway-green ingest-worker-green ui-green
fi

if ! run_pre_switch_checks "$NEXT"; then
  log "aborting deploy before traffic switch; stopping failed slot $NEXT"
  stop_slot "$NEXT"
  echo "$TAG" >> "$FAILED_TAGS_FILE"
  record_history "deploy-aborted" "$NEXT" "$TAG" "pre-switch-failed;kept=$ACTIVE:$LIVE_TAG"
  exit 5
fi

if ! switch_edge_to "$NEXT"; then
  stop_slot "$NEXT"
  echo "$TAG" >> "$FAILED_TAGS_FILE"
  record_history "switch-failed" "$NEXT" "$TAG" "nginx-test-failed;kept=$ACTIVE:$LIVE_TAG"
  exit 6
fi

if ! verify_edge; then
  log "post-switch edge verification FAILED; rolling back automatically to $ACTIVE:$LIVE_TAG"
  switch_edge_to "$ACTIVE" || true
  stop_slot "$NEXT"
  echo "$TAG" >> "$FAILED_TAGS_FILE"
  record_history "auto-rollback" "$ACTIVE" "$LIVE_TAG" "rejected=$NEXT:$TAG"
  exit 7
fi

echo "$NEXT" > "$STATE_DIR/active-slot"
echo "$TAG"  > "$STATE_DIR/active-tag"
record_history "deploy-ok" "$NEXT" "$TAG" "previous=$ACTIVE:$LIVE_TAG"
log "DEPLOY_OK env=$DEPLOY_ENV slot=$NEXT tag=$TAG (previous slot $ACTIVE retained for instant rollback)"













































































