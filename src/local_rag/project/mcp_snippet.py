"""Claude Desktop MCP config snippet for exported projects."""

from __future__ import annotations

import json
from pathlib import Path

from local_rag import config
from local_rag.project.manifest import ProjectManifest


def build_mcp_snippet(manifest: ProjectManifest) -> dict:
    app_name = manifest.project_id.replace("-", "_")
    mcp_path = config.PROJECT_ROOT / "apps" / app_name / "mcp_server.py"
    if not mcp_path.is_file():
        mcp_path = config.PROJECT_ROOT / "mcp_server" / "server.py"
    python = "python"
    return {
        "mcpServers": {
            f"{manifest.display_name or manifest.project_id}": {
                "command": python,
                "args": [str(mcp_path.resolve())],
                "env": {},
            }
        }
    }


def mcp_snippet_text(manifest: ProjectManifest) -> str:
    return json.dumps(build_mcp_snippet(manifest), indent=2)
