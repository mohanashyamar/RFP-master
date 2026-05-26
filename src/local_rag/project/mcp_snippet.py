"""Claude Desktop MCP config snippet for exported projects."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from local_rag import config
from local_rag.project.manifest import ProjectManifest


def _resolve_python_command() -> str:
    root = config.PROJECT_ROOT
    candidates = (
        root / ".venv" / "Scripts" / "python.exe",
        root / ".venv" / "bin" / "python",
    )
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate.resolve())
    return sys.executable


def build_mcp_snippet(manifest: ProjectManifest) -> dict:
    from local_rag.org.storage import resolve_project_org_context

    app_name = manifest.project_id.replace("-", "_")
    mcp_path = config.PROJECT_ROOT / "apps" / app_name / "mcp_server.py"
    if not mcp_path.is_file():
        mcp_path = config.PROJECT_ROOT / "mcp_server" / "server.py"
    python = _resolve_python_command()
    env: dict[str, str] = {}
    org_id, scope_node_id = resolve_project_org_context(manifest.project_id)
    if org_id:
        env["ORG_ID"] = org_id
    if scope_node_id:
        env["SCOPE_NODE_ID"] = scope_node_id
    env["PROJECT_ID"] = manifest.project_id
    return {
        "mcpServers": {
            f"{manifest.display_name or manifest.project_id}": {
                "command": python,
                "args": [str(mcp_path.resolve())],
                "env": env,
            }
        }
    }


def mcp_snippet_text(manifest: ProjectManifest) -> str:
    return json.dumps(build_mcp_snippet(manifest), indent=2)
