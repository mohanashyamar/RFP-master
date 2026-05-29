"""Org-unified vector path resolution."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.design.compiler import compile_library
from local_rag.design.loader import default_library_design
from local_rag.design.schema import default_platform_design
from local_rag.org.isolation import OrgIsolationError
from local_rag.org.storage import (
    org_collection_name,
    org_vector_db_path_relative,
    resolve_vector_index_for_project,
)
from local_rag.project.loader import load_manifest, save_manifest
from local_rag.project.manifest import new_project_manifest
from local_rag.workspace.operations import add_node
from local_rag.workspace.org import create_organization
from local_rag.workspace.schema import NODE_COLLECTION


@pytest.fixture
def org_vector_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    from local_rag.workspace.loader import clear_workspace_cache, workspace_path

    if workspace_path().is_file():
        workspace_path().unlink()
    clear_workspace_cache()
    save_manifest(new_project_manifest("coll-1", display_name="Coll"))
    _, _, root = create_organization(display_name="Acme", org_id="acme")
    add_node(
        node_type=NODE_COLLECTION,
        display_name="Coll",
        parent_id=root.id,
        project_id="coll-1",
    )
    yield "acme"


def test_resolve_vector_index_uses_org_path_when_linked(org_vector_env: str) -> None:
    org_id = org_vector_env
    index = resolve_vector_index_for_project("coll-1", {})
    assert org_id in index["path"]
    assert index["path"] == org_vector_db_path_relative(org_id)


def test_compile_library_writes_org_index(org_vector_env: str) -> None:
    org_id = org_vector_env
    platform = default_platform_design("Acme")
    design = default_library_design("coll-1")
    _, issues = compile_library(design, platform=platform, org_id=org_id)
    assert not any(i.severity == "block" for i in issues)
    loaded = load_manifest("coll-1")
    assert loaded is not None
    assert "_workspace/orgs/" in str(loaded.index.get("path", ""))


def test_org_collection_name_is_distinct_for_hyphen_and_underscore() -> None:
    assert org_collection_name("org-a") != org_collection_name("org_a")


def test_org_collection_name_rejects_invalid_characters() -> None:
    with pytest.raises(OrgIsolationError):
        org_collection_name("org/a")
