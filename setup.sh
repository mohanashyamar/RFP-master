#!/usr/bin/env bash
# One-command setup after unzipping this repository (no Docker registry).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
exec bash "$ROOT/scripts/docker/setup-from-zip.sh" "$@"
