#!/bin/sh
set -eu

APP_USER=appuser

prepare_dirs() {
  mkdir -p \
    /app/vector_db \
    /app/logs \
    /app/knowledge_base \
    /app/projects/_workspace \
    /app/.cache/model-registry
  if [ -w /app/models/local ] 2>/dev/null; then
    mkdir -p /app/models/local
  fi
}

migrate_model_registry() {
  legacy="/app/models/local/registry.json"
  target="/app/.cache/model-registry/registry.json"
  if [ -f "$legacy" ] && [ ! -f "$target" ]; then
    cp "$legacy" "$target" 2>/dev/null || true
  fi
}

ensure_workspace() {
  if [ ! -f /app/projects/_workspace/workspace.yaml ]; then
    cat > /app/projects/_workspace/workspace.yaml <<'EOF'
schema_version: 3
organizations: []
organization:
  display_name: Organization
  storage_profile: local
structure:
  nodes: []
  schema:
    node_types:
    - organization
    - division
    - team
    - collection
    library_types:
    - collection
    - library
    root_type: organization
EOF
  fi
}

chown_mounts() {
  chown -R "${APP_USER}:${APP_USER}" \
    /app/vector_db \
    /app/logs \
    /app/knowledge_base \
    /app/projects \
    /app/.cache/model-registry
}

prepare_dirs
migrate_model_registry
ensure_workspace

if [ "$(id -u)" = "0" ]; then
  chown_mounts
  exec gosu "${APP_USER}" "$@"
fi

exec "$@"
