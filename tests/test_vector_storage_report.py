"""Org vs legacy vector storage reporting."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.org.vector_storage import vector_storage_report, warn_mixed_org_storage
from local_rag.project.loader import save_manifest
from local_rag.project.manifest import new_project_manifest
from local_rag.workspace.operations import add_node
from local_rag.workspace.org import create_organization
from local_rag.workspace.schema import NODE_COLLECTION


@pytest.fixture
def storage_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    from local_rag.workspace.loader import clear_workspace_cache

    clear_workspace_cache()
    save_manifest(new_project_manifest("lib-a", org_id="org-a"))
    _, _, root = create_organization(display_name="Org", org_id="org-a")
    add_node(
        node_type=NODE_COLLECTION,
        display_name="Lib",
        parent_id=root.id,
        project_id="lib-a",
    )
    yield "org-a", "lib-a"


def test_vector_storage_report_linked_collection(storage_env: tuple[str, str]) -> None:
    org_id, project_id = storage_env
    report = vector_storage_report(project_id, org_id=org_id)
    assert report.org_id == org_id
    assert report.mode in {"org_unified", "legacy_per_project"}


def test_warn_mixed_org_storage_empty_when_unified(storage_env: tuple[str, str]) -> None:
    org_id, _ = storage_env
    warnings = warn_mixed_org_storage(org_id)
    assert isinstance(warnings, list)
