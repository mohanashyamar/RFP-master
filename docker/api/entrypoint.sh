#!/bin/sh
set -eu

APP_USER=appuser

prepare_dirs() {
  mkdir -p \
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
    /app/logs \
    /app/knowledge_base \
    /app/projects
}

prepare_dirs
ensure_workspace

if [ "$(id -u)" = "0" ]; then
  chown_mounts
  exec python -c "import os, pwd, sys; u = pwd.getpwnam('appuser'); os.setgid(u.pw_gid); os.setuid(u.pw_uid); os.execvp(sys.argv[1], sys.argv[1:])" "$@"
fi

exec "$@"
