"""RAG Builder design compile tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.design.compiler import compile_all, compile_platform
from local_rag.design.loader import load_platform_design, platform_design_path, save_platform_design
from local_rag.design.schema import PlatformDesign, default_platform_design
from local_rag.design.validator import validate_platform_design
from local_rag.project.loader import load_manifest, save_manifest
from local_rag.project.manifest import ProjectManifest
from local_rag.workspace.loader import load_workspace, save_workspace, workspace_path
from local_rag.workspace.schema import OrganizationRecord, StructureNode, WorkspaceManifest


@pytest.fixture
def isolated_builder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    ws_dir = projects / "_workspace"
    ws_dir.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.design.loader.workspace_root", lambda: ws_dir)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws_dir)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    if platform_design_path().is_file():
        platform_design_path().unlink()
    if workspace_path().is_file():
        workspace_path().unlink()
    yield tmp_path


def test_default_platform_design_valid(isolated_builder: Path) -> None:
    design = default_platform_design("Acme")
    issues = validate_platform_design(design)
    assert not any(i.severity == "block" for i in issues)


def test_compile_platform_writes_workspace(isolated_builder: Path) -> None:
    design = default_platform_design("Acme Corp")
    struct = design.blocks["structure"]
    struct["nodes"].append({
        "id": "lib-1",
        "type": "collection",
        "display_name": "Policies",
        "parent_id": "org-root",
        "sort_order": 0,
        "project_id": "policies",
    })
    save_platform_design(design)
    ws, issues = compile_platform(design)
    assert not any(i.severity == "block" for i in issues)
    assert ws.structure_schema is not None
    assert load_manifest("policies") is not None


def test_compile_platform_preserves_workspace_libraries(isolated_builder: Path) -> None:
    """Infrastructure Save must not drop collections added in the structure editor."""
    ws = WorkspaceManifest(
        schema_version=3,
        organizations=[OrganizationRecord(id="default", display_name="Test", storage_profile="local")],
        nodes=[
            StructureNode(
                id="node-org",
                type="organization",
                display_name="Test",
                parent_id=None,
                org_id="default",
            ),
            StructureNode(
                id="node-proposals",
                type="collection",
                display_name="Proposals (example)",
                parent_id="node-org",
                org_id="default",
                project_id="proposals",
            ),
        ],
        structure_schema={
            "node_types": ["organization", "division", "team", "collection", "library"],
            "library_types": ["collection", "library"],
            "root_type": "organization",
        },
    )
    save_workspace(ws)
    save_manifest(ProjectManifest(project_id="proposals", display_name="Proposals (example)"))

    design = load_platform_design(org_id="default", create_if_missing=True)
    struct = design.blocks.setdefault("structure", {})
    struct["nodes"] = [
        {
            "id": "org-root",
            "type": "organization",
            "display_name": "Test",
            "parent_id": None,
            "sort_order": 0,
        },
    ]
    save_platform_design(design, org_id="default")

    result = compile_all(design, org_id="default")
    ws_after = load_workspace()
    project_ids = {n.project_id for n in ws_after.nodes if n.project_id}
    assert "proposals" in project_ids
    assert "proposals" in (result.get("libraries_compiled") or [])
