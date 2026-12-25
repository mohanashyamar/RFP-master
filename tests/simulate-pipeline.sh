#!/usr/bin/env bash
# Safe local end-to-end simulation of staging + production blue/green delivery.
# Uses a temp directory and mock docker/curl shims; never touches live containers or AWS.
set -euo pipefail

SETUP_DIR="${1:-/workspace/nexus-finish/pipeline-setup}"
TMP="$(mktemp -d /tmp/rfp-pipeline-sim.XXXXXX)"
trap 'rm -rf "$TMP"' EXIT

mkdir -p "$TMP/app/deploy/edge" "$TMP/bin" "$TMP/mock-images"
cp "$SETUP_DIR"/deploy/*.sh "$TMP/app/deploy/"
cp "$SETUP_DIR"/deploy/edge/* "$TMP/app/deploy/edge/"
chmod +x "$TMP/app/deploy/"*.sh

# Create mock immutable commit-tagged images
for tag in aaaa1111bbbb cccc2222dddd deadbeef0000 badedge12345; do
  touch "$TMP/mock-images/rfp-local_rfp-api_$tag"
  touch "$TMP/mock-images/rfp-local_rfp-ui_$tag"
done

# Mock docker shim supporting image inspect, compose up/stop/exec (wget/nginx)
cat > "$TMP/bin/docker" <<'MOCK'
#!/usr/bin/env bash
set -euo pipefail
SIM_TMP="${SIM_TMP:?}"
if [ "$1" = "image" ] && [ "$2" = "inspect" ]; then
  key="$(echo "$3" | tr '/:' '__')"
  [ -f "$SIM_TMP/mock-images/$key" ] && exit 0 || exit 1
fi
if [ "$1" = "compose" ]; then
  shift
  proj=""
  while [ $# -gt 0 ]; do
    case "$1" in
      -p) proj="$2"; shift 2 ;;
      --env-file|-f|--profile) shift 2 ;;
      up|stop|exec) cmd="$1"; shift; break ;;
      *) shift ;;
    esac
  done
  case "${cmd:-}" in
    up)
      # Record which tag is running in which project/slot
      echo "up:$proj:$*" >> "$SIM_TMP/docker.log"
      exit 0
      ;;
    stop)
      echo "stop:$proj:$*" >> "$SIM_TMP/docker.log"
      exit 0
      ;;
    exec)
      shift # -T
      svc="$1"; shift
      if [ "$svc" = "edge" ] && [ "$1" = "nginx" ]; then
        echo "nginx:$proj:$*" >> "$SIM_TMP/docker.log"
        exit 0
      fi
      # Pre-switch wget probe: inspect active tag for this slot
      env_name="$( [ "$proj" = "rfp-staging" ] && echo "staging" || echo "prod" )"
      slot_key="$( [ "$svc" = "ui" ] && echo "BLUE_TAG" || echo "GREEN_TAG" )"
      tag="$(awk -F= -v k="$slot_key" '$1==k {print $2}' "$SIM_TMP/app/deploy/state/$env_name/release.env" | tail -n1)"
      if [ "$tag" = "deadbeef0000" ]; then
        echo "  HTTP/1.1 503 Service Unavailable" >&2
      else
        echo "  HTTP/1.1 200 OK" >&2
      fi
      exit 0
      ;;
  esac
fi
exit 0
MOCK

# Mock curl shim for post-switch edge verification
cat > "$TMP/bin/curl" <<'MOCK'
#!/usr/bin/env bash
set -euo pipefail
SIM_TMP="${SIM_TMP:?}"
url="${@: -1}"
env_name="prod"
case "$url" in *18081*) env_name="staging" ;; esac
up="$(cat "$SIM_TMP/app/deploy/state/$env_name/active-upstream.conf")"
slot_key="BLUE_TAG"
case "$up" in *ui-green*) slot_key="GREEN_TAG" ;; esac
tag="$(awk -F= -v k="$slot_key" '$1==k {print $2}' "$SIM_TMP/app/deploy/state/$env_name/release.env" | tail -n1)"
if [ "$tag" = "badedge12345" ]; then
  printf '502'
else
  printf '200'
fi
MOCK

chmod +x "$TMP/bin/docker" "$TMP/bin/curl"
export PATH="$TMP/bin:$PATH"
export SIM_TMP="$TMP"
export APP_DIR="$TMP/app"
export PROBE_SLEEP_SECONDS=0
export EDGE_VERIFY_PROBES=2

echo "=== 1. Dry-run checks (staging & prod) ==="
bash "$APP_DIR/deploy/env-deploy.sh" --env staging aaaa1111bbbb --dry-run
bash "$APP_DIR/deploy/env-deploy.sh" --env prod aaaa1111bbbb --dry-run

echo "=== 2. Staging deploy of immutable SHA aaaa1111bbbb ==="
bash "$APP_DIR/deploy/env-deploy.sh" --env staging aaaa1111bbbb --source local
[ "$(cat "$APP_DIR/deploy/state/staging/active-tag")" = "aaaa1111bbbb" ]
[ "$(cat "$APP_DIR/deploy/state/staging/active-slot")" = "green" ]
[ "$(cat "$APP_DIR/deploy/state/prod/active-tag")" = "none" ] # Prod completely untouched!

echo "=== 3. Staging bad release deadbeef0000 (pre-switch fail -> aborted, live untouched) ==="
set +e
bash "$APP_DIR/deploy/env-deploy.sh" --env staging deadbeef0000 --source local
rc=$?
set -e
[ "$rc" -eq 5 ]
[ "$(cat "$APP_DIR/deploy/state/staging/active-tag")" = "aaaa1111bbbb" ]
grep -qxF "deadbeef0000" "$APP_DIR/deploy/state/staging/failed-tags"

echo "=== 4. Refusal to redeploy failed tag deadbeef0000 ==="
set +e
bash "$APP_DIR/deploy/env-deploy.sh" --env staging deadbeef0000 --source local
rc=$?
set -e
[ "$rc" -eq 3 ]

echo "=== 5. Staging post-switch edge failure badedge12345 (automatic rollback) ==="
set +e
bash "$APP_DIR/deploy/env-deploy.sh" --env staging badedge12345 --source local
rc=$?
set -e
[ "$rc" -eq 7 ]
[ "$(cat "$APP_DIR/deploy/state/staging/active-tag")" = "aaaa1111bbbb" ]
[ "$(cat "$APP_DIR/deploy/state/staging/active-slot")" = "green" ]

echo "=== 6. Promote EXACT immutable SHA aaaa1111bbbb to prod ==="
bash "$APP_DIR/deploy/env-deploy.sh" --env prod aaaa1111bbbb --source local
[ "$(cat "$APP_DIR/deploy/state/prod/active-tag")" = "aaaa1111bbbb" ]
[ "$(cat "$APP_DIR/deploy/state/prod/active-slot")" = "green" ]

echo "=== 7. Deploy second prod release cccc2222dddd then manual rollback ==="
bash "$APP_DIR/deploy/env-deploy.sh" --env prod cccc2222dddd --source local
[ "$(cat "$APP_DIR/deploy/state/prod/active-tag")" = "cccc2222dddd" ]
[ "$(cat "$APP_DIR/deploy/state/prod/active-slot")" = "blue" ]

bash "$APP_DIR/deploy/env-rollback.sh" --env prod
[ "$(cat "$APP_DIR/deploy/state/prod/active-tag")" = "aaaa1111bbbb" ]
[ "$(cat "$APP_DIR/deploy/state/prod/active-slot")" = "green" ]

echo "=== 8. Deploy history audit trails ==="
echo "--- STAGING HISTORY ---"
cat "$APP_DIR/deploy/state/staging/deploy-history.log"
echo "--- PROD HISTORY ---"
cat "$APP_DIR/deploy/state/prod/deploy-history.log"
echo "SIMULATION_ALL_PASSED"
