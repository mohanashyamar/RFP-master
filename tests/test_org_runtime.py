"""Organization warm runtime."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.org_registry import get_org_registry
from local_rag.project.manifest import new_project_manifest
from local_rag.project.loader import save_manifest
from local_rag.workspace.org import create_organization, project_ids_for_org
from local_rag.workspace.operations import add_node
from local_rag.workspace.schema import NODE_COLLECTION


@pytest.fixture
def org_runtime_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: projects / "_workspace")
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    import local_rag.org_registry as org_reg_mod
    import local_rag.project_registry as proj_reg_mod

    org_reg_mod._org_registry = None
    proj_reg_mod._registry = None
    from local_rag.workspace.loader import clear_workspace_cache, workspace_path

    ws_path = workspace_path()
    if ws_path.is_file():
        ws_path.unlink()
    clear_workspace_cache()
    m1 = new_project_manifest("lib-one", display_name="Lib One")
    m2 = new_project_manifest("lib-two", display_name="Lib Two")
    save_manifest(m1)
    save_manifest(m2)
    _, _, root = create_organization(display_name="Test Org", org_id="test-org")
    add_node(node_type=NODE_COLLECTION, display_name="C1", parent_id=root.id, project_id="lib-one")
    add_node(node_type=NODE_COLLECTION, display_name="C2", parent_id=root.id, project_id="lib-two")
    yield "test-org"


def test_start_org_warms_all_collections(org_runtime_env: str) -> None:
    org_id = org_runtime_env
    registry = get_org_registry()
    assert project_ids_for_org(org_id) == ["lib-one", "lib-two"]
    status = registry.start_org(org_id)
    assert status.warmed_count == 2
    assert registry.is_org_running(org_id)
    registry.stop_org(org_id)
    assert not registry.is_org_running(org_id)
