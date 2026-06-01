#!/bin/sh
set -eu

APP_USER=appuser

prepare_dirs() {
  mkdir -p \
    /app/vector_db \
    /app/logs \
    /app/knowledge_base \
    /app/projects/_workspace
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
    /app/projects
}

prepare_dirs
ensure_workspace

if [ "$(id -u)" = "0" ]; then
  chown_mounts
  exec gosu "${APP_USER}" "$@"
fi

exec "$@"
