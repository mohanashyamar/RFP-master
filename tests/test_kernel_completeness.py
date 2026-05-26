"""Kernel completeness probes (code-derived invariants)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from local_rag.ingest.pipeline import IngestPipeline
from local_rag.ingest.running_registry import is_ingest_running, mark_ingest_finished, mark_ingest_started
from local_rag.org.isolation import OrgIsolationError, filter_project_ids_for_org, require_org_id
from local_rag.workspace.scoped_search import execute_scoped_search


def test_require_org_id_raises_without_context(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    from local_rag.org.context import set_active_org_id
    from local_rag.workspace.loader import clear_workspace_cache

    clear_workspace_cache()
    set_active_org_id(None)
    with pytest.raises(OrgIsolationError):
        require_org_id()


def test_filter_project_ids_requires_org(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    from local_rag.org.context import set_active_org_id
    from local_rag.workspace.loader import clear_workspace_cache

    clear_workspace_cache()
    set_active_org_id(None)
    with pytest.raises(OrgIsolationError):
        filter_project_ids_for_org(["demo"])


def test_execute_scoped_search_empty_scope_status() -> None:
    outcome = execute_scoped_search([], query="x", max_results=3)
    assert outcome.status == "empty_scope"


def test_ingest_pipeline_marks_running_registry() -> None:
    mark_ingest_finished("probe-project")
    with patch("local_rag.ingest.build_db.build_database") as mock_build:
        from local_rag.ingest.types import IngestResult

        mock_build.return_value = IngestResult(added=0, deleted=0, unchanged=0)
        with patch("local_rag.org.isolation.require_org_id"):
            with patch("local_rag.ingest.pipeline_scope.resolve_ingest_project_id", return_value="probe-project"):
                IngestPipeline().run([])
    assert not is_ingest_running("probe-project")


def test_public_api_exports_generation_and_org() -> None:
    import local_rag

    for name in (
        "GenerationPipeline",
        "OrgIsolationError",
        "probe_health",
        "require_org_id",
        "vector_storage_report",
    ):
        assert hasattr(local_rag, name), f"missing export: {name}"
