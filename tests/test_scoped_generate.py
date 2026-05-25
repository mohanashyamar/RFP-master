"""Scoped generate policy tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.index.types import SearchResult
from local_rag.project.loader import save_manifest
from local_rag.project.manifest import new_project_manifest
from local_rag.workspace.loader import load_workspace, workspace_path
from local_rag.workspace.operations import add_node
from local_rag.workspace.scoped_search import ScopedSearchHit
from local_rag.workspace.scoped_generate import resolve_generator_project_id
from local_rag.workspace.schema import NODE_COLLECTION, NODE_DIVISION


@pytest.fixture
def isolated_workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr(
        "local_rag.workspace.loader.workspace_root",
        lambda: projects / "_workspace",
    )
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    if workspace_path().is_file():
        workspace_path().unlink()
    save_manifest(new_project_manifest("alpha-kb", display_name="Alpha"))
    save_manifest(new_project_manifest("beta-kb", display_name="Beta"))
    return projects


def _fake_hit(project_id: str, score: float) -> ScopedSearchHit:
    return ScopedSearchHit(
        project_id=project_id,
        result=SearchResult(
            document="doc",
            source=f"{project_id}.md",
            doc_type="md",
            page="1",
            vector_score=score,
            rerank_score=score,
            chunk_id=f"{project_id}-chunk",
        ),
    )


def test_resolve_generator_prefers_collection_scope_project(isolated_workspace: Path) -> None:
    workspace = load_workspace()
    root = workspace.root()
    assert root is not None
    collection = add_node(
        node_type=NODE_COLLECTION,
        display_name="Alpha Library",
        parent_id=root.id,
        project_id="gamma-kb",
    )[1]
    generator_project_id = resolve_generator_project_id(
        collection.id,
        hits=[_fake_hit("beta-kb", 0.91)],
    )
    assert generator_project_id == "gamma-kb"


def test_resolve_generator_uses_top_hit_with_stable_tiebreak(isolated_workspace: Path) -> None:
    workspace = load_workspace()
    root = workspace.root()
    assert root is not None
    division = add_node(
        node_type=NODE_DIVISION,
        display_name="Legal",
        parent_id=root.id,
    )[1]
    add_node(
        node_type=NODE_COLLECTION,
        display_name="Alpha Library",
        parent_id=division.id,
        project_id="gamma-kb",
    )
    add_node(
        node_type=NODE_COLLECTION,
        display_name="Beta Library",
        parent_id=division.id,
        project_id="delta-kb",
    )
    generator_project_id = resolve_generator_project_id(
        division.id,
        hits=[_fake_hit("delta-kb", 0.88), _fake_hit("gamma-kb", 0.88)],
    )
    assert generator_project_id == "delta-kb"
