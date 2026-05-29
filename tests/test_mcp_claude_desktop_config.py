"""Claude Desktop MCP config snippets (stdio via mcp-remote)."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.org.mcp_snippet import (
    build_claude_desktop_mcp_snippet,
    claude_desktop_server_key,
)
from local_rag.workspace.org import create_organization


@pytest.fixture()
def workspace_orgs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: projects / "_workspace")
    from local_rag.workspace.loader import workspace_path

    if workspace_path().is_file():
        workspace_path().unlink()
    create_organization(display_name="Acme Corp", org_id="acme")
    create_organization(display_name="Beta LLC", org_id="beta")


def test_claude_desktop_server_key_is_stable() -> None:
    assert claude_desktop_server_key("rfp") == "smartd-rfp"


def test_build_claude_desktop_mcp_snippet_uses_stdio_bridge(workspace_orgs: None) -> None:
    snippet = build_claude_desktop_mcp_snippet("acme")
    assert snippet["org_id"] == "acme"
    assert snippet["mcp_server_key"] == "smartd-acme"
    block = snippet["mcpServers"]["smartd-acme"]
    assert block["command"] == "npx"
    assert "mcp-remote" in block["args"][1]
    assert "http://127.0.0.1:8081/mcp" in block["args"]
    assert "--allow-http" in block["args"]
    assert "X-Org-Id:acme" in block["args"]
    assert "url" not in block
    assert block["env"]["SMARTD_API_KEY"] == ""


def test_claude_desktop_keys_unique_per_org(workspace_orgs: None) -> None:
    key_a = build_claude_desktop_mcp_snippet("acme")["mcp_server_key"]
    key_b = build_claude_desktop_mcp_snippet("beta")["mcp_server_key"]
    assert key_a != key_b
