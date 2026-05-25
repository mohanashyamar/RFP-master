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
schema_version: 2
organization:
  display_name: Organization
  storage_profile: local
structure:
  nodes:
  - id: org-root
    type: organization
    display_name: Organization
    parent_id: null
    sort_order: 0
  schema:
    node_types:
    - organization
    - division
    - team
    - collection
    - library
    library_types:
    - collection
    - library
    root_type: organization
EOF
fi

exec "$@"
