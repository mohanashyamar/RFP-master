#!/usr/bin/env bash
# Shared environment-aware blue/green deploy helpers for staging and production.
set -euo pipefail

log() { printf '[%s] [%s] %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "${DEPLOY_ENV:-unset}" "$*"; }

init_env_paths() {
  DEPLOY_ENV="${1:?env required (staging|prod)}"
  case "$DEPLOY_ENV" in
    staging)
      COMPOSE_PROJECT="${COMPOSE_PROJECT:-rfp-staging}"
      ENV_COMPOSE_OVERLAY="compose/docker-compose.staging.yml"
      EDGE_URL="${EDGE_URL:-http://127.0.0.1:18081}"
      ;;
    prod)
      COMPOSE_PROJECT="${COMPOSE_PROJECT:-rfp-prod}"
      ENV_COMPOSE_OVERLAY="compose/docker-compose.prod.yml"
      EDGE_URL="${EDGE_URL:-http://127.0.0.1:18080}"
      ;;
    *)
      echo "ERROR: unsupported environment '$DEPLOY_ENV' (expected staging or prod)" >&2
      return 2
      ;;
  esac
  APP_DIR="${APP_DIR:-$(pwd)}"
  STATE_DIR="$APP_DIR/deploy/state/$DEPLOY_ENV"
  HISTORY_FILE="$STATE_DIR/deploy-history.log"
  FAILED_TAGS_FILE="$STATE_DIR/failed-tags"
  RELEASE_ENV_FILE="$STATE_DIR/release.env"
  mkdir -p "$STATE_DIR"
  [ -f "$STATE_DIR/active-slot" ] || echo "blue" > "$STATE_DIR/active-slot"
  [ -f "$STATE_DIR/active-tag" ] || echo "none" > "$STATE_DIR/active-tag"
  [ -f "$STATE_DIR/active-upstream.conf" ] || cp "$APP_DIR/deploy/edge/upstream-blue.conf" "$STATE_DIR/active-upstream.conf"
  [ -f "$RELEASE_ENV_FILE" ] || printf 'BLUE_TAG=none\nGREEN_TAG=none\n' > "$RELEASE_ENV_FILE"
  touch "$HISTORY_FILE" "$FAILED_TAGS_FILE"
}

active_slot() { cat "$STATE_DIR/active-slot"; }
other_slot()  { [ "$(active_slot)" = "blue" ] && echo "green" || echo "blue"; }
slot_api()    { [ "$1" = "blue" ] && echo "api" || echo "api-green"; }
slot_ui()     { [ "$1" = "blue" ] && echo "ui" || echo "ui-green"; }
slot_mcp()    { [ "$1" = "blue" ] && echo "mcp-gateway" || echo "mcp-gateway-green"; }
slot_ingest() { [ "$1" = "blue" ] && echo "ingest-worker" || echo "ingest-worker-green"; }

record_history() {
  # $1=action $2=slot $3=tag $4=note
  printf '%s\tenv=%s\taction=%s\tslot=%s\ttag=%s\tnote=%s\n'     "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$DEPLOY_ENV" "$1" "$2" "$3" "${4:-ok}" >> "$HISTORY_FILE"
}

set_slot_tag() {
  local slot="$1" tag="$2" key
  key="$( [ "$slot" = "blue" ] && echo "BLUE_TAG" || echo "GREEN_TAG" )"
  grep -v "^$key=" "$RELEASE_ENV_FILE" > "$RELEASE_ENV_FILE.tmp" || true
  printf '%s=%s\n' "$key" "$tag" >> "$RELEASE_ENV_FILE.tmp"
  mv "$RELEASE_ENV_FILE.tmp" "$RELEASE_ENV_FILE"
}

get_slot_tag() {
  local key
  key="$( [ "$1" = "blue" ] && echo "BLUE_TAG" || echo "GREEN_TAG" )"
  awk -F= -v k="$key" '$1==k {print $2}' "$RELEASE_ENV_FILE" | tail -n1
}

dc_cmd() {
  docker compose -p "$COMPOSE_PROJECT"     --env-file "$APP_DIR/.env.$DEPLOY_ENV"     --env-file "$RELEASE_ENV_FILE"     -f "$APP_DIR/docker-compose.yml"     -f "$APP_DIR/docker-compose.raas.yml"     -f "$APP_DIR/docker-compose.pgvector.yml"     -f "$APP_DIR/docker-compose.prod-slim.yml"     -f "$APP_DIR/docker-compose.cd.yml"     -f "$APP_DIR/$ENV_COMPOSE_OVERLAY"     --profile pgvector "$@"
}

dcg_cmd() {
  dc_cmd --profile green "$@"
}

slot_http_code() {
  local slot="$1" path="$2"
  dcg_cmd exec -T "$(slot_ui "$slot")"     wget -S -O /dev/null "http://127.0.0.1:8080$path" 2>&1     | awk '/^  HTTP\//{c=$2} END{print (c==""?"000":c)}'
}

run_pre_switch_checks() {
  local slot="$1" fails=0 code i
  for path in /api/health/live /api/health/ready /; do
    code="$(slot_http_code "$slot" "$path")"
    log "pre-switch $slot GET $path -> $code"
    [ "$code" = "200" ] || fails=$((fails+1))
  done
  for i in 1 2 3; do
    code="$(slot_http_code "$slot" /api/health/ready)"
    [ "$code" = "200" ] || { fails=$((fails+1)); log "stability probe $i for $slot -> $code"; }
    sleep "${PROBE_SLEEP_SECONDS:-1}"
  done
  if [ "$fails" -eq 0 ]; then
    log "pre-switch checks PASSED for $slot"
    return 0
  fi
  log "pre-switch checks FAILED for $slot ($fails failures)"
  return 1
}

switch_edge_to() {
  local target="$1" prev
  prev="$(cat "$STATE_DIR/active-upstream.conf")"
  cp "$APP_DIR/deploy/edge/upstream-$target.conf" "$STATE_DIR/active-upstream.conf"
  if ! dc_cmd exec -T edge nginx -t >/dev/null 2>&1; then
    printf '%s\n' "$prev" > "$STATE_DIR/active-upstream.conf"
    log "nginx config test FAILED; kept previous upstream"
    return 1
  fi
  dc_cmd exec -T edge nginx -s reload
  log "edge switched to $target"
}

edge_http_code() {
  curl -s -o /dev/null -w '%{http_code}' --max-time 5 "$EDGE_URL$1" || echo "000"
}

verify_edge() {
  local probes="${EDGE_VERIFY_PROBES:-5}" bad=0 i c1 c2
  for ((i=1; i<=probes; i++)); do
    c1="$(edge_http_code /api/health/ready)"
    c2="$(edge_http_code /)"
    if [ "$c1" != "200" ] || [ "$c2" != "200" ]; then
      bad=$((bad+1))
    fi
    sleep "${PROBE_SLEEP_SECONDS:-1}"
  done
  log "edge verification: $probes probes, $bad failed"
  [ "$bad" -le "${EDGE_MAX_FAILURES:-0}" ]
}

stop_slot() {
  local slot="$1"
  dcg_cmd stop "$(slot_ui "$slot")" "$(slot_api "$slot")" "$(slot_mcp "$slot")" "$(slot_ingest "$slot")" >/dev/null 2>&1 || true
}
