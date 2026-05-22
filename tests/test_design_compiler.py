"""RAG Builder design compile tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.design.compiler import compile_platform
from local_rag.design.loader import load_platform_design, platform_design_path, save_platform_design
from local_rag.design.schema import PlatformDesign, default_platform_design
from local_rag.design.validator import validate_platform_design
from local_rag.project.loader import load_manifest
from local_rag.workspace.loader import workspace_path


@pytest.fixture
def isolated_builder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    ws_dir = projects / "_workspace"
    ws_dir.mkdir()
    monkeypatch.setattr("local_rag.project.loader.PROJECTS_ROOT", projects)
    monkeypatch.setattr("local_rag.design.loader.WORKSPACE_ROOT", ws_dir)
    monkeypatch.setattr("local_rag.workspace.loader.WORKSPACE_ROOT", ws_dir)
    monkeypatch.setattr("local_rag.design.credentials._WORKSPACE_ROOT", ws_dir)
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
