"""Ingest org context resolution (project-scoped uploads without active org)."""

from __future__ import annotations

from pathlib import Path
from contextlib import nullcontext
from unittest.mock import patch

import pytest

from api.ingest_runtime import _run_pipeline_sync
from local_rag.org.context import get_active_org_id, reset_active_org_id, set_active_org_id
from local_rag.org.isolation import OrgIsolationError, require_org_for_ingest


def test_require_org_for_ingest_from_project_id() -> None:
    with patch(
        "local_rag.org.storage.resolve_project_org_context",
        return_value=("org-a", "node-1"),
        autospec=True,
    ), patch(
        "local_rag.org.isolation.load_workspace",
        autospec=True,
    ) as load_ws:
        load_ws.return_value.organization_by_id.return_value = object()
        assert require_org_for_ingest("lib-a") == "org-a"


def test_require_org_for_ingest_raises_without_project_or_active_org() -> None:
    with patch("local_rag.org.isolation.get_active_org_id", return_value=None, autospec=True), patch(
        "local_rag.org.storage.resolve_project_org_context",
        return_value=(None, None),
        autospec=True,
    ):
        with pytest.raises(OrgIsolationError, match="Organization context is required"):
            require_org_for_ingest(None)


def test_run_pipeline_sync_uses_explicit_org_id() -> None:
    class FakeManifest:
        def to_dict(self) -> dict[str, str]:
            return {"project_id": "lib-a"}

    class FakePipeline:
        def run(self, *_args, **_kwargs):
            return "ok"

    captured: dict[str, str | None] = {}
    token = set_active_org_id("org-a")
    try:
        def _set_org(org_id: str | None) -> object:
            captured["pipeline_org"] = org_id
            return set_active_org_id(org_id)

        with (
            patch("local_rag.org.storage.resolve_project_org_context", return_value=("org-b", "node-1"), autospec=True),
            patch("local_rag.org.context.set_active_org_id", side_effect=_set_org, autospec=True),
            patch("local_rag.project.loader.load_manifest", return_value=FakeManifest(), autospec=True),
            patch("local_rag.runtime_config.snapshot.RuntimeSnapshot.from_manifest", return_value=object(), autospec=True),
            patch("local_rag.core.context.RAGContext.for_snapshot", return_value=object(), autospec=True),
            patch("local_rag.project_scope.project_runtime_scope", return_value=nullcontext(), autospec=True),
            patch("local_rag.ingest.pipeline.IngestPipeline.from_context", return_value=FakePipeline(), autospec=True),
        ):
            result = _run_pipeline_sync(
                project_id="lib-a",
                staged_paths=[],
                clean_first=False,
                formats=None,
                org_id="org-a",
            )
        assert result == "ok"
        assert captured["pipeline_org"] == "org-a"
        assert get_active_org_id() == "org-a"
    finally:
        reset_active_org_id(token)


def test_run_pipeline_sync_restores_previous_org_context() -> None:
    class FakeManifest:
        def to_dict(self) -> dict[str, str]:
            return {"project_id": "lib-a"}

    class FakePipeline:
        def run(self, *_args, **_kwargs):
            return "ok"

    token = set_active_org_id("org-a")
    try:
        with (
            patch("local_rag.org.storage.resolve_project_org_context", return_value=("org-b", "node-1"), autospec=True),
            patch("local_rag.project.loader.load_manifest", return_value=FakeManifest(), autospec=True),
            patch("local_rag.runtime_config.snapshot.RuntimeSnapshot.from_manifest", return_value=object(), autospec=True),
            patch("local_rag.core.context.RAGContext.for_snapshot", return_value=object(), autospec=True),
            patch("local_rag.project_scope.project_runtime_scope", return_value=nullcontext(), autospec=True),
            patch("local_rag.ingest.pipeline.IngestPipeline.from_context", return_value=FakePipeline(), autospec=True),
        ):
            result = _run_pipeline_sync(
                project_id="lib-a",
                staged_paths=[],
                clean_first=False,
                formats=None,
            )
        assert result == "ok"
        assert get_active_org_id() == "org-a"
    finally:
        reset_active_org_id(token)


def test_worker_process_job_sets_org_from_queue_record(monkeypatch) -> None:
    from api.workers import ingest_worker

    captured: dict[str, object] = {}
    prior = set_active_org_id(None)

    class FakeRecord:
        org_id = "org-queue"
        namespace = "lib-a"
        payload = {
            "project_id": "lib-a",
            "staged_paths": [],
            "clean_first": False,
            "formats": None,
            "phase": "ingest:lib-a",
            "sweep_removed_sources": False,
        }
        status = "queued"
        started_at = None
        logs: list[str] = []

        def to_dict(self) -> dict:
            return {"status": "done", "logs": []}

    def _fake_run_ingest_job(request) -> None:
        captured["active_org"] = get_active_org_id()
        captured["org_id_kwarg"] = request.org_id

    try:
        monkeypatch.setattr(ingest_worker, "_requeue_when_embedding_unavailable", lambda *_a, **_k: False)
        monkeypatch.setattr(ingest_worker, "_requeue_when_wrong_tenant", lambda *_a, **_k: False)
        monkeypatch.setattr(ingest_worker.ingest_job_repository, "get", lambda _jid: FakeRecord())
        monkeypatch.setattr(ingest_worker.ingest_job_repository, "update", lambda _rec: None)
        monkeypatch.setattr(ingest_worker, "run_ingest_job", _fake_run_ingest_job)
        monkeypatch.setattr(ingest_worker, "_flush_logs_to_redis", lambda *_a, **_k: None)
        ingest_worker._process_job("job-1", "ingest:queue")
        assert captured["active_org"] == "org-queue"
        assert captured["org_id_kwarg"] == "org-queue"
        assert get_active_org_id() is None
    finally:
        reset_active_org_id(prior)


def test_resolve_ingest_state_org_id_raises_for_unlinked_collection() -> None:
    from local_rag.ingest.file_state import resolve_ingest_state_org_id

    with patch(
        "local_rag.org.storage.require_project_org_id",
        side_effect=OrgIsolationError("not linked"),
        autospec=True,
    ):
        with pytest.raises(OrgIsolationError, match="not linked"):
            resolve_ingest_state_org_id("bench-proj")


def test_resolve_ingest_state_org_id_raises_without_project_id() -> None:
    from local_rag.ingest.file_state import resolve_ingest_state_org_id

    with pytest.raises(OrgIsolationError, match="project_id is required"):
        resolve_ingest_state_org_id(None)


def test_assert_ingest_org_context_rejects_stale_active_org() -> None:
    from local_rag.ingest.org_context import assert_ingest_org_context

    token = set_active_org_id("org-a")
    try:
        with patch(
            "local_rag.ingest.org_context.require_project_org_id",
            return_value="org-b",
            autospec=True,
        ), patch(
            "local_rag.ingest.org_context.get_active_org_id",
            return_value="org-a",
            autospec=True,
        ):
            with pytest.raises(OrgIsolationError, match="does not match"):
                assert_ingest_org_context("lib-a")
    finally:
        reset_active_org_id(token)


def test_assert_ingest_org_context_always_sets_canonical_org() -> None:
    from local_rag.ingest.org_context import assert_ingest_org_context

    with patch(
        "local_rag.ingest.org_context.require_project_org_id",
        return_value="org-b",
        autospec=True,
    ), patch(
        "local_rag.ingest.org_context.get_active_org_id",
        return_value=None,
        autospec=True,
    ), patch("local_rag.ingest.org_context.set_active_org_id", autospec=True) as set_org_mock:
        assert_ingest_org_context("lib-a")
    set_org_mock.assert_called_once_with("org-b")


def test_save_file_hashes_requires_org_id_without_legacy_flag() -> None:
    from local_rag.ingest.file_state import save_file_hashes

    with pytest.raises(OrgIsolationError, match="org_id is required"):
        save_file_hashes("demo", {"a.txt": "hash"})


def test_resolve_ingest_backend_name_raises_without_manifest() -> None:
    from local_rag.ingest.index_persist import IngestConfigError, resolve_ingest_backend_name

    with patch("local_rag.runtime_config.state.get_request_manifest", return_value=None, autospec=True):
        with pytest.raises(IngestConfigError, match="Request manifest required"):
            resolve_ingest_backend_name()


def test_resolve_ingest_backend_name_propagates_manifest_errors() -> None:
    from local_rag.ingest.index_persist import resolve_ingest_backend_name

    with patch(
        "local_rag.runtime_config.state.get_request_manifest",
        side_effect=RuntimeError("db timeout"),
        autospec=True,
    ):
        with pytest.raises(RuntimeError, match="db timeout"):
            resolve_ingest_backend_name()


def test_build_database_resets_org_context_after_run(tmp_path: Path) -> None:
    from local_rag.ingest.types import IngestResult

    doc = tmp_path / "a.txt"
    doc.write_text("hello world content", encoding="utf-8")
    prior = set_active_org_id(None)
    try:
        with (
            patch(
                "local_rag.ingest.build_db.resolve_ingest_project_id",
                return_value="lib-a",
                autospec=True,
            ),
            patch(
                "local_rag.ingest.org_context.resolve_ingest_project_id",
                return_value="lib-a",
                autospec=True,
            ),
            patch(
                "local_rag.ingest.org_context.require_project_org_id",
                return_value="org-a",
                autospec=True,
            ),
            patch(
                "local_rag.ingest.build_db.execute_ingest_pipeline",
                return_value=IngestResult(
                    added=0,
                    deleted=0,
                    unchanged=0,
                    org_id="org-a",
                    project_id="lib-a",
                ),
                autospec=True,
            ),
            patch("local_rag.ingest.build_db._maybe_activate_context", autospec=True),
            patch(
                "local_rag.ingest.build_db.collect_source_files_with_skips",
                return_value=([], []),
                autospec=True,
            ),
            patch("local_rag.ingest.build_db.log_ingest_banner", autospec=True),
        ):
            from local_rag.ingest.build_db import build_database

            build_database([str(doc)], ctx=object())
        assert get_active_org_id() is None
    finally:
        reset_active_org_id(prior)


def test_execute_ingest_pipeline_populates_result_org_fields() -> None:
    from local_rag.ingest.build_db_flow import IngestPipelineOptions, execute_ingest_pipeline
    from local_rag.ingest.build_db_run import IngestRunStats
    from local_rag.ingest.types import IngestResult

    token = set_active_org_id("org-a")
    try:
        mock_stats = IngestRunStats()
        mock_stats.added = 1
        with (
            patch(
                "local_rag.ingest.build_db_flow.open_ingest_collection",
                return_value=(None, None, None),
                autospec=True,
            ),
            patch(
                "local_rag.ingest.build_db_flow._ingest_into_collection",
                return_value=(mock_stats, "2026-01-01T00:00:00Z", True, 0.0),
                autospec=True,
            ),
            patch(
                "local_rag.ingest.build_db_flow.resolve_ingest_backend_name",
                return_value="pgvector",
                autospec=True,
            ),
        ):
            result = execute_ingest_pipeline(
                IngestPipelineOptions(
                    all_files=[],
                    clean_first=False,
                    dry_run=True,
                    effective_sweep=False,
                    project_id="lib-a",
                    roots=None,
                    cancel_token=None,
                    setup_errors=[],
                    started=0.0,
                ),
                embedding_fn=object(),
                cfg=object(),
                emit_progress=lambda *_args: None,
            )
        assert isinstance(result, IngestResult)
        assert result.org_id == "org-a"
        assert result.project_id == "lib-a"
    finally:
        reset_active_org_id(token)


def test_clean_first_without_project_id_raises() -> None:
    from local_rag.ingest.build_db_flow import IngestPipelineOptions, execute_ingest_pipeline

    token = set_active_org_id("org-a")
    try:
        with pytest.raises(OrgIsolationError, match="project_id is required when clean_first"):
            execute_ingest_pipeline(
                IngestPipelineOptions(
                    all_files=[],
                    clean_first=True,
                    dry_run=False,
                    effective_sweep=False,
                    project_id=None,
                    roots=None,
                    cancel_token=None,
                    setup_errors=[],
                    started=0.0,
                ),
                embedding_fn=object(),
                cfg=object(),
                emit_progress=lambda *_args: None,
            )
    finally:
        reset_active_org_id(token)


def test_ingest_running_scope_requires_project_id_by_default() -> None:
    from local_rag.ingest.pipeline_scope import ingest_running_scope

    with pytest.raises(OrgIsolationError, match="project_id is required"):
        with ingest_running_scope(None):
            pass
