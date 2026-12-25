"""Organization delete must not call delete_node on the org root."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.workspace.loader import clear_workspace_cache, load_workspace, workspace_path
from local_rag.workspace.org import create_organization, delete_organization
from local_rag.workspace.operations import add_node
from local_rag.workspace.schema import NODE_COLLECTION


@pytest.fixture
def org_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    if workspace_path().is_file():
        workspace_path().unlink()
    clear_workspace_cache()
    yield


def test_delete_organization_removes_root_and_record(org_workspace) -> None:
    from local_rag.project.loader import save_manifest
    from local_rag.project.manifest import new_project_manifest

    save_manifest(new_project_manifest("coll-x", display_name="Coll X"))
    _, record, root = create_organization(display_name="Temp Org", org_id="temp-org")
    add_node(
        node_type=NODE_COLLECTION,
        display_name="Coll X",
        parent_id=root.id,
        project_id="coll-x",
    )
    from unittest.mock import patch

    with patch("local_rag.vectorstore.chroma_client.purge_org_chroma"), patch(
        "local_rag.org.metadata_ops.purge_project_chunks",
        return_value=0,
    ):
        removed = delete_organization("temp-org", hard_projects=False)
    assert "coll-x" in removed
    manifest = load_workspace()
    assert manifest.organization_by_id("temp-org") is None
    assert manifest.org_root("temp-org") is None
    assert not any(n.org_id == "temp-org" for n in manifest.nodes)


def test_empty_workspace_passes_validation(org_workspace) -> None:
    from local_rag.workspace.loader import save_workspace
    from local_rag.workspace.schema import WorkspaceManifest
    from local_rag.workspace.validator import validate_workspace

    empty = WorkspaceManifest(
        schema_version=3,
        organization={},
        organizations=[],
        nodes=[],
        structure_schema={"node_types": ["organization", "division", "team", "collection"]},
    )
    blocking = [i for i in validate_workspace(empty) if i.severity == "block"]
    assert blocking == []
    save_workspace(empty)


def test_create_organization_keeps_existing_orgs_when_yaml_is_absent(
    org_workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A missing workspace.yaml must not replace the manifest already in the store."""
    from local_rag.workspace.schema import WorkspaceManifest

    create_organization(display_name="Org A", org_id="org-a")
    existing = load_workspace()
    saved: dict[str, WorkspaceManifest] = {}

    def _load(*, create_if_missing: bool = True) -> WorkspaceManifest:
        assert create_if_missing is False
        return existing

    monkeypatch.setattr("local_rag.workspace.org.load_workspace", _load)
    monkeypatch.setattr(
        "local_rag.workspace.org.save_workspace",
        lambda manifest: saved.__setitem__("manifest", manifest),
    )
    monkeypatch.setattr("local_rag.org.storage.ensure_org_vector_store", lambda _oid: None)
    monkeypatch.setattr(
        "local_rag.design.loader.load_platform_design",
        lambda **_kwargs: object(),
    )
    if workspace_path().is_file():
        workspace_path().unlink()

    create_organization(display_name="Org B", org_id="org-b")
    manifest = saved["manifest"]
    assert manifest.organization_by_id("org-a") is not None
    assert manifest.organization_by_id("org-b") is not None


def test_delete_node_rejects_organization_root(org_workspace) -> None:
    from local_rag.workspace.operations import delete_node

    _, _, root = create_organization(display_name="Keep Root", org_id="keep-root")
    with pytest.raises(ValueError, match="Cannot delete the organization root from the structure tree"):
        delete_node(root.id, cascade=True)
