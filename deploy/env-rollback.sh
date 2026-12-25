#!/usr/bin/env bash
# Environment-aware manual rollback to the previous blue/green slot.
# Usage: env-rollback.sh --env staging|prod [--dry-run]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib-env-deploy.sh
source "$SCRIPT_DIR/lib-env-deploy.sh"

ENV_NAME=""
DRY_RUN=0

while [ $# -gt 0 ]; do
  case "$1" in
    --env) ENV_NAME="${2:?}"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    *) echo "Unknown arg: $1" >&2; exit 2 ;;
  esac
done

[ -n "$ENV_NAME" ] || { echo "Usage: $0 --env staging|prod [--dry-run]" >&2; exit 2; }
init_env_paths "$ENV_NAME"

ACTIVE="$(active_slot)"
PREV="$(other_slot)"
ACTIVE_TAG="$(cat "$STATE_DIR/active-tag")"
PREV_TAG="$(get_slot_tag "$PREV")"

if [ -z "$PREV_TAG" ] || [ "$PREV_TAG" = "none" ]; then
  log "ERROR: no previous tag recorded in slot $PREV"
  exit 3
fi

if [ "$DRY_RUN" -eq 1 ]; then
  log "DRY-RUN rollback env=$DEPLOY_ENV from $ACTIVE($ACTIVE_TAG) -> $PREV($PREV_TAG)"
  exit 0
fi

log "starting rollback from $ACTIVE($ACTIVE_TAG) to $PREV($PREV_TAG)"
if [ "$PREV" = "blue" ]; then
  dc_cmd up -d --no-deps api mcp-gateway ingest-worker ui
else
  dcg_cmd up -d --no-deps api-green mcp-gateway-green ingest-worker-green ui-green
fi

if ! run_pre_switch_checks "$PREV"; then
  log "ERROR: rollback target $PREV($PREV_TAG) failed health checks; keeping $ACTIVE($ACTIVE_TAG)"
  record_history "rollback-aborted" "$ACTIVE" "$ACTIVE_TAG" "target=$PREV:$PREV_TAG"
  exit 4
fi

switch_edge_to "$PREV"
if ! verify_edge; then
  log "ERROR: edge verification failed after rollback; reverting to $ACTIVE($ACTIVE_TAG)"
  switch_edge_to "$ACTIVE" || true
  record_history "rollback-reverted" "$ACTIVE" "$ACTIVE_TAG" "target=$PREV:$PREV_TAG"
  exit 5
fi

echo "$PREV"     > "$STATE_DIR/active-slot"
echo "$PREV_TAG" > "$STATE_DIR/active-tag"
stop_slot "$ACTIVE"
record_history "rollback-ok" "$PREV" "$PREV_TAG" "from=$ACTIVE:$ACTIVE_TAG"
log "ROLLBACK_OK env=$DEPLOY_ENV slot=$PREV tag=$PREV_TAG"
