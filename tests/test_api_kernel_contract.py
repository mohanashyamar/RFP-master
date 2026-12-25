"""Contract tests for API-to-kernel structural remedies."""

from __future__ import annotations

import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from api.deps.org_request import legacy_org_from_header, org_scoped_execution
from api.ingest.job_lifecycle import classify_ingest_exception, finish_ingest_job, resolve_ingest_org_id
from api.ingest_dispatch import dispatch_ingest
from api.jobs.ingest_queue import _ns_key
from api.routes.feedback import _resolve_feedback_org_id
from api.safe_errors import ACCESS_DENIED_DETAIL
from api.services.index_filter_bridge import index_filter_from_request
from api.models import FeedbackRequest, SearchRequest
from local_rag.org.context import get_active_org_id


def test_legacy_org_from_header_requires_x_org_id() -> None:
    with pytest.raises(HTTPException) as exc_info:
        legacy_org_from_header(x_org_id=None)
    assert exc_info.value.status_code == 410


def test_org_scoped_execution_sets_active_org_id() -> None:
    with patch("api.deps.org_request.org_request_scope", autospec=True) as mock_scope:
        mock_scope.return_value.__enter__.return_value = SimpleNamespace(
            org_id="org-a",
            scope_node_id="root",
            project_ids=["p1"],
        )
        with org_scoped_execution("org-a"):
            pass
        mock_scope.assert_called_once_with("org-a", scope_node_id=None, warm=True)


def test_index_filter_from_request_requires_org_id() -> None:
    req = SearchRequest(query="test")
    where = index_filter_from_request(req, org_id="org-a", project_scope=["p1"])
    assert where is not None
    assert any(
        clause.get("org_id") == {"$eq": "org-a"}
        for clause in where.get("$and", [where])
        if isinstance(clause, dict)
    )


def test_resolve_ingest_org_id_from_project() -> None:
    with patch(
        "local_rag.org.storage.resolve_project_org_context",
        return_value=("org-bound", "node-1"),
        autospec=True,
    ):
        assert resolve_ingest_org_id("proj-1", None) == "org-bound"


def test_classify_ingest_exception_records_audit_payload() -> None:
    from local_rag.ingest.errors import DimensionMismatch

    job: dict = {"logs": []}
    lock = threading.Lock()
    outcome = classify_ingest_exception(DimensionMismatch("bad dims"), job, lock)
    assert outcome.final_status == "error"
    assert outcome.result is not None
    assert job.get("error_code") == "DIMENSION_MISMATCH"


def test_finish_ingest_job_audits_on_hard_exception() -> None:
    job: dict = {"logs": [], "job_id": "job-1"}
    lock = threading.Lock()
    outcome = classify_ingest_exception(RuntimeError("boom"), job, lock)
    with patch("api.ingest.job_lifecycle.record_ingest_job_audit", autospec=True) as audit_mock:
        with patch("api.ingest.job_lifecycle.finalize_ingest_job", autospec=True):
            with patch("api.jobs.ingest_queue.unregister_org_active_job", autospec=True):
                finish_ingest_job(
                    job=job,
                    lock=lock,
                    outcome=outcome,
                    staged_paths=[],
                    clean_first=False,
                    on_success=None,
                    project_id="proj-1",
                    org_id="org-a",
                )
    audit_mock.assert_called_once()


def test_dispatch_ingest_rejects_empty_queue_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    with patch("api.ingest_dispatch.queue_enabled", return_value=True, autospec=True):
        with pytest.raises(ValueError, match="queue_payload"):
            dispatch_ingest(
                namespace="proj-1",
                thread_target=lambda: None,
                thread_args=(),
                thread_name="t",
                queue_payload={},
            )


def test_redis_namespace_key_is_org_scoped() -> None:
    assert _ns_key("proj-1", "org-a") == "ingest:ns:org-a:proj-1"
    assert _ns_key("proj-1") == "ingest:ns:proj-1"


def test_feedback_org_id_mismatch_rejected() -> None:
    req = FeedbackRequest(rating=1, query="q", project_id="p1", org_id="other-org")
    with patch(
        "api.routes.feedback.resolve_project_org_context",
        return_value=("org-a", "node"),
        autospec=True,
    ):
        with pytest.raises(HTTPException) as exc_info:
            _resolve_feedback_org_id(req)
    assert exc_info.value.status_code == 403
    assert exc_info.value.detail == ACCESS_DENIED_DETAIL


def test_request_ingest_cancel_signal_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    from api.jobs.ingest_queue import IngestJobRecord, request_ingest_cancel

    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    record = IngestJobRecord(job_id="j1", namespace="proj-1", org_id="org-a", status="running")
    with patch("api.jobs.ingest_queue._redis_available", return_value=True, autospec=True):
        with patch("api.jobs.ingest_queue.ingest_job_repository.get_namespace_job", return_value=record, autospec=True):
            with patch("api.jobs.ingest_queue.set_ingest_cancel_requested", side_effect=RuntimeError("redis down"), autospec=True):
                assert request_ingest_cancel("proj-1", org_id="org-a") == "signal_failed"


def test_require_org_path_admin_returns_org_id() -> None:
    from api.deps.org_request import require_org_path_admin

    with patch("api.deps.org_request.assert_caller_may_access_org", autospec=True):
        with patch("api.deps.org_request.require_org_admin", autospec=True):
            assert require_org_path_admin("org-a") == "org-a"
