#!/usr/bin/env sh
# Dev stack preflight — resolve ports and write .env.local
set -e
cd "$(dirname "$0")/.."
python scripts/dev_stack_preflight.py "$@"
