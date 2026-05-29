#!/bin/sh
set -eu

mkdir -p \
  /app/vector_db \
  /app/logs \
  /app/knowledge_base \
  /app/models/local \
  /app/projects/_workspace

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

exec "$@"
