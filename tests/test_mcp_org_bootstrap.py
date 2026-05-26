"""MCP org binding enforcement."""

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


def test_mcp_requires_org_id_when_multi_org(mcp_org_env, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ORG_ID", raising=False)
    monkeypatch.delenv("MCP_REQUIRE_ORG_ID", raising=False)
    from local_rag.org import mcp_bootstrap

    with pytest.raises(SystemExit):
        mcp_bootstrap.enforce_mcp_org_binding()


def test_mcp_accepts_explicit_org_id(mcp_org_env, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ORG_ID", "org-a")
    monkeypatch.delenv("PROJECT_ID", raising=False)
    from local_rag.org import mcp_bootstrap

    oid = mcp_bootstrap.enforce_mcp_org_binding()
    assert oid == "org-a"
