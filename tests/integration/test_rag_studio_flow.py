"""RAG Studio project + compatibility integration smoke tests."""

from __future__ import annotations

import pytest

from local_rag.compatibility import resolve_user_status, validate_project
from local_rag.project.loader import (
    apply_project,
    duplicate_project,
    load_manifest,
    new_project_manifest,
    save_manifest,
)
from local_rag.project.model_assignment import set_project_models


@pytest.fixture
def studio_project(tmp_path, monkeypatch):
    projects_root = tmp_path / "projects"
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects_root)
    monkeypatch.setattr(
        "local_rag.project.context._active_file",
        lambda: projects_root / ".active_project",
    )
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: projects_root / "_workspace")
    pid = "test-studio-kb"
    manifest = new_project_manifest(pid, display_name="Test Studio KB")
    save_manifest(manifest)
    from tests.workspace_link import link_project_to_org

    link_project_to_org(monkeypatch, projects_root, pid)
    yield pid


def test_create_apply_validate(studio_project: str) -> None:
    manifest = load_manifest(studio_project)
    assert manifest is not None
    issues = apply_project(manifest, sync_process_runtime=False)
    assert resolve_user_status(issues) in ("ready", "restart_required", "rebuild_required")


def test_duplicate_project(studio_project: str) -> None:
    dup = duplicate_project(studio_project, "test-studio-kb-copy")
    assert dup.project_id == "test-studio-kb-copy"
    assert dup.index_fingerprint is None
    assert "vector_db" in dup.index.get("path", "")


def test_embedding_change_blocks_when_indexed(studio_project: str) -> None:
    manifest = load_manifest(studio_project)
    assert manifest is not None
    manifest.index_fingerprint = {
        "embedding_model": "BAAI/bge-small-en-v1.5",
        "dimensions": 384,
        "embedding_family": "bge",
        "chunk_tokens": 512,
        "overlap_tokens": 64,
        "reranker_model": "BAAI/bge-reranker-base",
        "ingested_at": "2026-01-01T00:00:00Z",
    }
    set_project_models(manifest, embedding_model="BAAI/bge-base-en-v1.5")
    save_manifest(manifest)
    issues = validate_project(manifest.to_dict())
    codes = {i.code for i in issues}
    assert "DIMENSION_MISMATCH" in codes
