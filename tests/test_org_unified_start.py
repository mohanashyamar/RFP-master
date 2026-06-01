"""Org start warms each project collection."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from local_rag.org.storage import ensure_org_vector_store
from local_rag.org_registry import get_org_registry
from local_rag.project.loader import save_manifest
from local_rag.project.manifest import new_project_manifest
from local_rag.workspace.operations import add_node
from local_rag.workspace.org import create_organization
from local_rag.workspace.schema import NODE_COLLECTION


@pytest.fixture
def org_start_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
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

    if workspace_path().is_file():
        workspace_path().unlink()
    clear_workspace_cache()
    save_manifest(new_project_manifest("lib-one", org_id="u-org"))
    save_manifest(new_project_manifest("lib-two", org_id="u-org"))
    _, _, root = create_organization(display_name="U Org", org_id="u-org")
    ensure_org_vector_store("u-org")
    add_node(node_type=NODE_COLLECTION, display_name="C1", parent_id=root.id, project_id="lib-one")
    add_node(node_type=NODE_COLLECTION, display_name="C2", parent_id=root.id, project_id="lib-two")
    yield "u-org"


def test_start_org_loads_each_project_collection(org_start_env: str) -> None:
    org_id = org_start_env
    load_calls: list[str] = []

    def _track_load() -> bool:
        load_calls.append("load")
        return True

    with patch("local_rag.org_registry.vectorstore.load", side_effect=_track_load):
        with patch("local_rag.org_registry.vectorstore.is_ready", return_value=True):
            with patch(
                "local_rag.project_registry.RAGContext.for_snapshot",
                return_value=MagicMock(),
            ):
                registry = get_org_registry()
                status = registry.start_org(org_id)
    assert status.running
    assert status.cache_warning is False
    assert load_calls.count("load") == 2
    registry.stop_org(org_id)
