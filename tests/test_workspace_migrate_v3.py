"""Workspace schema v3 migration."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.workspace.migrate_v3 import migrate_manifest_to_v3
from local_rag.workspace.schema import (
    NODE_ORGANIZATION,
    OrganizationRecord,
    StructureNode,
    WorkspaceManifest,
)
from local_rag.workspace.validator import validate_workspace


def test_migrate_v2_single_org_to_v3() -> None:
    manifest = WorkspaceManifest(
        schema_version=2,
        organization={"display_name": "Acme", "storage_profile": "local"},
        nodes=[
            StructureNode(
                id="root-1",
                type=NODE_ORGANIZATION,
                display_name="Acme",
                parent_id=None,
            ),
        ],
        structure_schema={
            "node_types": ["organization", "division", "team", "collection"],
            "library_types": ["collection"],
            "root_type": "organization",
        },
    )
    migrated = migrate_manifest_to_v3(manifest)
    assert migrated.schema_version == 3
    assert len(migrated.organizations) == 1
    assert migrated.organizations[0].display_name == "Acme"
    assert migrated.nodes[0].org_id == migrated.organizations[0].id
    issues = validate_workspace(migrated)
    assert not any(i.severity == "block" for i in issues)


def test_multi_org_validator_allows_two_roots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: projects / "_workspace")
    from local_rag.workspace.loader import clear_workspace_cache, workspace_path
    from local_rag.workspace.org import create_organization

    ws_path = workspace_path()
    if ws_path.is_file():
        ws_path.unlink()
    clear_workspace_cache()
    create_organization(display_name="Org A", org_id="org-a")
    create_organization(display_name="Org B", org_id="org-b")
    from local_rag.workspace.loader import load_workspace

    ws = load_workspace()
    assert len(ws.organizations) == 2
    assert len(ws.org_roots()) == 2
    issues = validate_workspace(ws)
    assert not any(i.severity == "block" for i in issues)
