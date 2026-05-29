"""MCP per-tool organization validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.workspace.org import create_organization


@pytest.fixture
def mcp_org_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    (projects / "_workspace").mkdir(parents=True)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: projects / "_workspace")
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    from local_rag.workspace.loader import clear_workspace_cache, workspace_path

    if workspace_path().is_file():
        workspace_path().unlink()
    clear_workspace_cache()
    create_organization(display_name="A", org_id="org-a")
    create_organization(display_name="B", org_id="org-b")
    yield


def test_validate_tool_org_id_rejects_unknown(mcp_org_env) -> None:
    from local_rag.org.mcp_bootstrap import validate_tool_org_id

    with pytest.raises(ValueError, match="not found"):
        validate_tool_org_id("missing-org")


def test_validate_tool_org_id_accepts_known(mcp_org_env) -> None:
    from local_rag.org.mcp_bootstrap import validate_tool_org_id

    validate_tool_org_id("org-a")
