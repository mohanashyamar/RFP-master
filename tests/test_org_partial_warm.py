"""Org runtime status when only some collections are started."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from local_rag.org_registry import get_org_registry
from local_rag.project.manifest import new_project_manifest
from local_rag.project.loader import save_manifest
from local_rag.project_registry import get_project_registry
from local_rag.workspace.org import create_organization, project_ids_for_org
from local_rag.workspace.operations import add_node
from local_rag.workspace.schema import NODE_COLLECTION


@pytest.fixture
def partial_warm_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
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
    save_manifest(new_project_manifest("lib-one", display_name="Lib One"))
    save_manifest(new_project_manifest("lib-two", display_name="Lib Two"))
    _, _, root = create_organization(display_name="Test Org", org_id="test-org")
    add_node(node_type=NODE_COLLECTION, display_name="C1", parent_id=root.id, project_id="lib-one")
    add_node(node_type=NODE_COLLECTION, display_name="C2", parent_id=root.id, project_id="lib-two")
    yield "test-org"


def test_single_collection_start_marks_org_partial(partial_warm_env: str) -> None:
    org_id = partial_warm_env
    org_registry = get_org_registry()
    project_registry = get_project_registry()
    assert not org_registry.is_org_running(org_id)
    with (
        patch("local_rag.vectorstore.load", return_value=True),
        patch("local_rag.core.context.RAGContext.for_snapshot", return_value=MagicMock()),
    ):
        project_registry.start("lib-one")
    status = org_registry.org_runtime_status(org_id)
    assert status.running is True
    assert status.warm_mode == "partial"
    assert status.warmed_count == 1
    assert "test-org" in org_registry.running_org_ids()
    project_registry.stop("lib-one")
