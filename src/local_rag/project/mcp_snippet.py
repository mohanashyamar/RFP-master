"""MCP config snippet for workspace-linked collections (HTTP gateway only)."""

from __future__ import annotations

import json

from local_rag.org.mcp_snippet import build_org_mcp_snippet
from local_rag.org.storage import require_project_org_id
from local_rag.project.manifest import ProjectManifest


def build_mcp_snippet(manifest: ProjectManifest) -> dict:
    org_id = require_project_org_id(manifest.project_id)
    return build_org_mcp_snippet(org_id)


def mcp_snippet_text(manifest: ProjectManifest) -> str:
    return json.dumps(build_mcp_snippet(manifest), indent=2)
