#!/usr/bin/env bash
# Pull-based release agent for staging or production (no SSH/SSM/IAM required).
# Polls GitHub Releases with a root-only read-only token (/opt/rfp/cd/github-token),
# verifies SHA-256 checksums against manifest.json, reuses immutable commit-SHA images
# when already built on the host (e.g. staging -> prod promotion), and calls env-deploy.sh.
# Usage: release-agent.sh --env staging|prod [--dry-run]
set -euo pipefail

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

REPO="${GITHUB_REPO:-mohanashyamar/RFP-master}"
API_BASE="${GITHUB_API_BASE:-https://api.github.com}"
TOKEN_FILE="${GITHUB_TOKEN_FILE:-/opt/rfp/cd/github-token}"
APP_DIR="${APP_DIR:-/opt/rfp/app}"
WORK_DIR="${AGENT_WORK_DIR:-/opt/rfp/cd/$ENV_NAME}"
LOCK_FILE="$WORK_DIR/agent.lock"

mkdir -p "$WORK_DIR/releases" "$WORK_DIR/state"
exec 9>"$LOCK_FILE"
flock -n 9 || exit 0

[ -r "$TOKEN_FILE" ] || { echo "RFP_RELEASE_AGENT_INSTALLED_NOT_ENABLED missing $TOKEN_FILE"; exit 0; }
TOKEN="$(tr -d '\r\n' < "$TOKEN_FILE")"
[ -n "$TOKEN" ] || { echo "RFP_RELEASE_AGENT_INSTALLED_NOT_ENABLED empty $TOKEN_FILE"; exit 0; }

PREFIX="$( [ "$ENV_NAME" = "staging" ] && echo "staging-" || echo "prod-" )"
RELEASES_JSON="$(curl -fsSL -H "Authorization: Bearer $TOKEN" -H "Accept: application/vnd.github+json"   "$API_BASE/repos/$REPO/releases?per_page=10")"

REL_META="$(python3 - "$PREFIX" <<'PY' <<< "$RELEASES_JSON"
import json, sys
prefix = sys.argv[1]
rels = json.load(sys.stdin)
for r in rels:
    tag = r.get("tag_name", "")
    if tag.startswith(prefix) and not r.get("draft"):
        assets = {a["name"]: a["url"] for a in r.get("assets", [])}
        print(json.dumps({"tag_name": tag, "assets": assets}))
        sys.exit(0)
PY
)"
[ -n "$REL_META" ] || exit 0

REL_TAG="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["tag_name"])' "$REL_META")"
SHA_TAG="${REL_TAG#"$PREFIX"}"

LAST_OK="$(cat "$WORK_DIR/state/last-success" 2>/dev/null || true)"
[ "$LAST_OK" = "$SHA_TAG" ] && exit 0
grep -qxF "$SHA_TAG" "$WORK_DIR/state/failed-tags" 2>/dev/null && exit 0

if [ "$DRY_RUN" -eq 1 ]; then
  echo "DRY-RUN agent env=$ENV_NAME would deploy release=$REL_TAG sha=$SHA_TAG"
  exit 0
fi

REL_DIR="$WORK_DIR/releases/$SHA_TAG"
mkdir -p "$REL_DIR"

# Download manifest.json and verify all artifact SHA-256 digests before touching Docker.
python3 - "$REL_META" "$REL_DIR" "$TOKEN" <<'PY'
import hashlib, json, pathlib, sys, urllib.request
meta = json.loads(sys.argv[1])
out = pathlib.Path(sys.argv[2])
tok = sys.argv[3]
def dl(url, dest):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}", "Accept": "application/octet-stream"})
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
        f.write(r.read())
dl(meta["assets"]["manifest.json"], out / "manifest.json")
m = json.loads((out / "manifest.json").read_text())
for key, info in m["artifacts"].items():
    fname = info["file"]
    dl(meta["assets"][fname], out / fname)
    got = hashlib.sha256((out / fname).read_bytes()).hexdigest()
    if got != info["sha256"]:
        sys.exit(f"SHA-256 mismatch for {fname}: expected {info['sha256']}, got {got}")
print("Verified manifest and SHA-256 checksums for", m["image_tag"])
PY

# Reuse immutable commit-tagged images if already built on this host (e.g. promoted from staging).
if ! docker image inspect "rfp-local/rfp-api:$SHA_TAG" >/dev/null 2>&1 ||    ! docker image inspect "rfp-local/rfp-ui:$SHA_TAG" >/dev/null 2>&1; then
  mkdir -p "$REL_DIR/src"
  unzip -qo "$REL_DIR/rfp-src-$SHA_TAG.zip" -d "$REL_DIR/src"
  SRC_DIR="$REL_DIR/src/RFP-master-src"
  tar -xzf "$REL_DIR/rfp-deploy-$SHA_TAG.tgz" -C "$SRC_DIR"
  export DOCKER_BUILDKIT=1
  docker build -q -f "$SRC_DIR/docker/api/Dockerfile" -t "rfp-local/rfp-api:$SHA_TAG" "$SRC_DIR" >/dev/null
  docker build -q -f "$SRC_DIR/docker/ui/Dockerfile" -t smartd-ui-base:build "$SRC_DIR" >/dev/null
  docker build -q -f "$SRC_DIR/docker/ui/Dockerfile.prod" -t "rfp-local/rfp-ui:$SHA_TAG" "$SRC_DIR" >/dev/null
fi

if APP_DIR="$APP_DIR" bash "$APP_DIR/deploy/env-deploy.sh" --env "$ENV_NAME" "$SHA_TAG" --source local; then
  echo "$SHA_TAG" > "$WORK_DIR/state/last-success"
else
  echo "$SHA_TAG" >> "$WORK_DIR/state/failed-tags"
  exit 1
fi
