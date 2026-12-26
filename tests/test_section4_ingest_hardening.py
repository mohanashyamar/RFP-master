"""Section 4 (Ingest) enterprise hardening tests."""

from __future__ import annotations

import asyncio
import io
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException, UploadFile

from api.ingest_jobs import IngestJobStore
from api.jobs import ingest_queue
from api.jobs.ingest_queue import (
    IngestJobRecord,
    ingest_job_repository,
    ingest_webhook_retry_depth,
    list_dlq_entries,
    lookup_ingest_job_snapshot,
    requeue_dlq_job,
)
from api.jobs.ingest_webhooks import (
    _MEMORY_WEBHOOK_RETRY,
    _MEMORY_WEBHOOK_RETRY_LOCK,
    enqueue_ingest_webhook,
    memory_webhook_retry_depth,
)
from api.services.ingest_file_delete import _find_staged_file, delete_ingest_file
from api.services.ingest_start import _reserve_local_job
from api.services.streaming_upload import write_upload_stream
from api.services.upload import assert_safe_filename, resolve_upload_name
from api.services.upload_validation import validate_archive_safety
from local_rag.org.isolation import OrgIsolationError


# ── 1. Upload & Archive Safety ────────────────────────────────────────────────


def test_filename_rejects_control_and_null_chars() -> None:
    with pytest.raises(HTTPException) as exc:
        assert_safe_filename("report\x00.pdf")
    assert exc.value.status_code == 400

    with pytest.raises(HTTPException):
        assert_safe_filename("report\n.pdf")

    safe, reason = resolve_upload_name("bad\x07name.txt", {".txt"})
    assert safe is None
    assert reason is not None


def test_streaming_upload_rejects_empty_file_and_cleans_up(tmp_path: Path) -> None:
    dest = tmp_path / "empty.txt"
    upload = UploadFile(filename="empty.txt", file=io.BytesIO(b""))
    with pytest.raises(ValueError, match="empty file"):
        asyncio.run(write_upload_stream(upload, dest))
    assert not dest.exists()


def test_streaming_upload_cleans_up_partial_file_on_stream_error(tmp_path: Path) -> None:
    class FailingUpload:
        filename = "broken.txt"

        def __init__(self) -> None:
            self._calls = 0

        async def read(self, _size: int = -1) -> bytes:
            self._calls += 1
            if self._calls == 1:
                return b"partial data"
            raise OSError("client disconnected")

    dest = tmp_path / "broken.txt"
    with pytest.raises(OSError, match="client disconnected"):
        asyncio.run(write_upload_stream(FailingUpload(), dest))
    assert not dest.exists()


def test_streaming_upload_enforces_max_bytes_and_cleans_up(tmp_path: Path) -> None:
    dest = tmp_path / "big.txt"
    upload = UploadFile(filename="big.txt", file=io.BytesIO(b"x" * 2048))
    with pytest.raises(ValueError, match="maximum upload size"):
        asyncio.run(write_upload_stream(upload, dest, max_bytes=512))
    assert not dest.exists()


def test_archive_safety_rejects_corrupt_zip_slip_and_oversized(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    corrupt = tmp_path / "corrupt.docx"
    corrupt.write_bytes(b"PK\x03\x04not-a-valid-zip")
    assert "corrupted" in (validate_archive_safety(corrupt) or "")

    slip = tmp_path / "slip.xlsx"
    with zipfile.ZipFile(slip, "w") as zf:
        zf.writestr("../escape.xml", "bad")
    assert "unsafe path" in (validate_archive_safety(slip) or "")

    bomb = tmp_path / "bomb.zip"
    with zipfile.ZipFile(bomb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("big.txt", "A" * 10_000)
    monkeypatch.setenv("INGEST_MAX_ARCHIVE_UNCOMPRESSED_BYTES", "1024")
    assert "uncompressed size" in (validate_archive_safety(bomb) or "")

    monkeypatch.delenv("INGEST_MAX_ARCHIVE_UNCOMPRESSED_BYTES", raising=False)
    valid = tmp_path / "valid.docx"
    with zipfile.ZipFile(valid, "w") as zf:
        zf.writestr("word/document.xml", "<w:document/>")
    assert validate_archive_safety(valid) is None


# ── 2. Deadlock & Concurrency Hardening ──────────────────────────────────────


def test_job_store_request_pause_does_not_deadlock() -> None:
    store = IngestJobStore()
    job, lock = store.namespace("proj-pause")
    with lock:
        job["running"] = True
    assert store.request_pause("proj-pause") is True
    assert store.is_pause_requested("proj-pause") is True
    store.clear_pause("proj-pause")
    assert store.is_pause_requested("proj-pause") is False


def test_reserve_local_job_does_not_deadlock_and_rejects_running() -> None:
    store = IngestJobStore()
    job, lock = store.namespace("proj-local")
    _reserve_local_job(namespace="proj-local", org_id="org-a", job=job, lock=lock)
    assert job["running"] is True
    assert job["status"] == "starting"
    with pytest.raises(HTTPException) as exc:
        _reserve_local_job(namespace="proj-local", org_id="org-a", job=job, lock=lock)
    assert exc.value.status_code == 409


# ── 3. Cross-Tenant Queue, DLQ & File Delete Isolation ───────────────────────


class _FakeRedis:
    def __init__(self) -> None:
        self.kv: dict[str, str] = {}
        self.lists: dict[str, list[str]] = {}
        self.sets: dict[str, set[str]] = {}

    def get(self, key: str):
        return self.kv.get(key)

    def set(self, key: str, value: str, **_kwargs):
        self.kv[key] = value
        return True

    def delete(self, key: str):
        self.kv.pop(key, None)

    def lpush(self, key: str, value: str):
        self.lists.setdefault(key, []).insert(0, value)

    def lrange(self, key: str, start: int, end: int):
        items = self.lists.get(key, [])
        if end < 0:
            end = len(items) + end
        return items[start : end + 1]

    def lrem(self, key: str, _count: int, value: str):
        items = self.lists.get(key, [])
        if value in items:
            items.remove(value)

    def llen(self, key: str) -> int:
        return len(self.lists.get(key, []))

    def sadd(self, key: str, value: str):
        self.sets.setdefault(key, set()).add(value)

    def scan_iter(self, match: str = "*", count: int = 50):
        prefix = match.rstrip("*")
        for k in list(self.lists.keys()):
            if k.startswith(prefix):
                yield k


def test_get_namespace_job_blocks_cross_org_legacy_key() -> None:
    fake = _FakeRedis()
    rec = IngestJobRecord(job_id="job-a", namespace="proj-1", org_id="org-a", status="running")
    fake.set("ingest:job:job-a", json.dumps(rec.to_dict()))
    fake.set("ingest:ns:proj-1", "job-a")

    with patch.object(ingest_queue, "_redis_client", return_value=fake, autospec=True):
        assert ingest_job_repository.get_namespace_job("proj-1", org_id="org-a") is not None
        assert ingest_job_repository.get_namespace_job("proj-1", org_id="org-b") is None


def test_lookup_job_snapshot_enforces_org_id() -> None:
    fake = _FakeRedis()
    rec = IngestJobRecord(job_id="job-a", namespace="proj-1", org_id="org-a", status="running")
    fake.set("ingest:job:job-a", json.dumps(rec.to_dict()))

    with (
        patch.object(ingest_queue, "_redis_available", return_value=True, autospec=True),
        patch.object(ingest_queue, "_redis_client", return_value=fake, autospec=True),
    ):
        assert lookup_ingest_job_snapshot("job-a", org_id="org-a") is not None
        assert lookup_ingest_job_snapshot("job-a", org_id="org-b") is None


def test_dlq_list_exact_limit_and_cross_org_requeue_blocked() -> None:
    fake = _FakeRedis()
    for idx in range(5):
        fake.lpush("ingest:dlq:org-a", json.dumps({"job_id": f"j{idx}", "org_id": "org-a"}))
    rec_a = IngestJobRecord(
        job_id="j0",
        namespace="proj-1",
        org_id="org-a",
        status="error",
        payload={"org_id": "org-a", "priority": "high"},
    )
    fake.set("ingest:job:j0", json.dumps(rec_a.to_dict()))
    # Plant a poisoned entry referencing org-a's job inside org-b's DLQ
    fake.lpush("ingest:dlq:org-b", json.dumps({"job_id": "j0", "org_id": "org-b"}))

    with (
        patch.object(ingest_queue, "_redis_available", return_value=True, autospec=True),
        patch.object(ingest_queue, "_redis_client", return_value=fake, autospec=True),
    ):
        items = list_dlq_entries(org_id="org-a", limit=3)
        assert len(items) == 3

        assert requeue_dlq_job("j0", org_id="org-b") is False
        assert requeue_dlq_job("j0", org_id="org-a") is True
        assert any("high" in k for k in fake.lists.keys())


def test_webhook_retry_depth_is_org_scoped() -> None:
    with _MEMORY_WEBHOOK_RETRY_LOCK:
        _MEMORY_WEBHOOK_RETRY.clear()
        _MEMORY_WEBHOOK_RETRY.extend([
            {"url": "https://a.example/hook", "org_id": "org-a", "attempt": 1},
            {"url": "https://a2.example/hook", "org_id": "org-a", "attempt": 1},
            {"url": "https://b.example/hook", "org_id": "org-b", "attempt": 1},
        ])
    try:
        with patch.object(ingest_queue, "_redis_available", return_value=False, autospec=True):
            assert memory_webhook_retry_depth(org_id="org-a") == 2
            assert memory_webhook_retry_depth(org_id="org-b") == 1
            assert ingest_webhook_retry_depth(org_id="org-a") == 2
            assert ingest_webhook_retry_depth(org_id="org-b") == 1
    finally:
        with _MEMORY_WEBHOOK_RETRY_LOCK:
            _MEMORY_WEBHOOK_RETRY.clear()


def test_find_staged_file_rejects_symlink_escape(tmp_path: Path) -> None:
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("top-secret")
    link = uploads / "secret.txt"
    link.symlink_to(outside)
    assert _find_staged_file(uploads, "secret.txt") is None


def test_delete_ingest_file_returns_403_on_org_isolation_error(tmp_path: Path) -> None:
    with (
        patch("api.services.ingest_file_delete.load_manifest", return_value=SimpleNamespace(), autospec=True),
        patch("api.services.ingest_file_delete.ingest_job_is_running", return_value=False, autospec=True),
        patch("api.services.ingest_file_delete.project_uploads_dir", return_value=tmp_path, autospec=True),
        patch(
            "local_rag.workspace.explorer.delete_scope_document",
            side_effect=OrgIsolationError("project belongs to another org"),
            autospec=True,
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            delete_ingest_file(project_id="proj-1", filename="doc.pdf", org_id="org-b")
        assert exc.value.status_code == 403


# ── 4. Webhook SSRF Protection ───────────────────────────────────────────────


def test_webhook_blocks_ssrf_targets_without_http_call(monkeypatch: pytest.MonkeyPatch) -> None:
    with _MEMORY_WEBHOOK_RETRY_LOCK:
        _MEMORY_WEBHOOK_RETRY.clear()
    monkeypatch.setattr("local_rag.security.egress_policy._allow_localhost", lambda: False)
    with patch("api.jobs.ingest_webhooks._post_webhook", autospec=True) as mock_post:
        enqueue_ingest_webhook(
            url="https://169.254.169.254/latest/meta-data/",
            body={"job_id": "j1"},
            org_id="org-a",
        )
        enqueue_ingest_webhook(
            url="https://10.0.0.1/internal",
            body={"job_id": "j2"},
            org_id="org-a",
        )
        enqueue_ingest_webhook(
            url="https://127.0.0.1/internal",
            body={"job_id": "j3"},
            org_id="org-a",
        )
        mock_post.assert_not_called()
    assert memory_webhook_retry_depth(org_id="org-a") == 0


# ── 5. Quota Net-Delta Accuracy on Re-Ingest ─────────────────────────────────


def test_incremental_dense_quota_uses_net_delta() -> None:
    from local_rag.ingest.incremental_dense import commit_incremental_dense_writes

    store = MagicMock()
    with (
        patch("local_rag.org.context.get_active_org_id", return_value="org-a", autospec=True),
        patch("local_rag.ingest.org_quota.ingest_org_chunk_quota", return_value=100, autospec=True),
        patch("local_rag.ingest.org_quota.org_indexed_chunk_count", return_value=95, autospec=True),
    ):
        # Replacing 10 chunks with 10 chunks -> net delta = 0 -> allowed even at 95/100
        commit_incremental_dense_writes(
            store,
            source_name="doc.pdf",
            ids_to_delete=[f"old-{i}" for i in range(10)],
            new_ids=[f"new-{i}" for i in range(10)],
            embed_texts=[f"t{i}" for i in range(10)],
            metas=[{"source": "doc.pdf"} for _ in range(10)],
        )
        store.upsert_batch.assert_called_once()

        # Replacing 2 chunks with 10 chunks -> net delta = +8 -> 95 + 8 = 103 > 100 -> blocked
        with pytest.raises(RuntimeError, match="quota exceeded"):
            commit_incremental_dense_writes(
                store,
                source_name="doc2.pdf",
                ids_to_delete=["old-1", "old-2"],
                new_ids=[f"new-{i}" for i in range(10)],
                embed_texts=[f"t{i}" for i in range(10)],
                metas=[{"source": "doc2.pdf"} for _ in range(10)],
            )


def test_incremental_chroma_quota_uses_net_delta() -> None:
    from local_rag.ingest.incremental_transaction import commit_incremental_writes

    coll = MagicMock()
    batch_add = MagicMock()
    with (
        patch("local_rag.org.context.get_active_org_id", return_value="org-a", autospec=True),
        patch("local_rag.ingest.org_quota.ingest_org_chunk_quota", return_value=50, autospec=True),
        patch("local_rag.ingest.org_quota.org_indexed_chunk_count", return_value=48, autospec=True),
    ):
        # Net delta = 0 (5 new replacing 5 old) -> succeeds
        commit_incremental_writes(
            coll,
            None,
            source_name="a.md",
            ids_to_delete=[f"o{i}" for i in range(5)],
            new_ids=[f"n{i}" for i in range(5)],
            embed_texts=[f"x{i}" for i in range(5)],
            metas=[{"source": "a.md"} for _ in range(5)],
            batch_add=batch_add,
        )
        batch_add.assert_called_once()

        # Net delta = +5 (5 new, 0 old) -> 48 + 5 = 53 > 50 -> blocked
        with pytest.raises(RuntimeError, match="quota exceeded"):
            commit_incremental_writes(
                coll,
                None,
                source_name="b.md",
                ids_to_delete=[],
                new_ids=[f"n{i}" for i in range(5)],
                embed_texts=[f"x{i}" for i in range(5)],
                metas=[{"source": "b.md"} for _ in range(5)],
                batch_add=batch_add,
            )


# ── 6. Resume & Reindex Route Hardening ──────────────────────────────────────


def test_resume_rejects_empty_checkpoint_org_and_preserves_checkpoint_on_dispatch_error() -> None:
    from api.routes.project_ingest import resume_project_ingest

    scope = SimpleNamespace(org_id="org-a")
    with (
        patch("api.routes.project_ingest.require_ingest_mutation_gates", return_value="org-a", autospec=True),
        patch("api.routes.project_ingest.load_manifest", return_value=SimpleNamespace(), autospec=True),
        patch(
            "api.jobs.ingest_checkpoints.load_ingest_checkpoint",
            return_value={"project_id": "proj-1", "org_id": "", "remaining_paths": ["/tmp/a.txt"]},
            autospec=True,
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            resume_project_ingest(project_id="proj-1", scope=scope, job_id="job-1")
        assert exc.value.status_code == 404

    clear_chk = MagicMock()
    clear_pause = MagicMock()
    with (
        patch("api.routes.project_ingest.require_ingest_mutation_gates", return_value="org-a", autospec=True),
        patch("api.routes.project_ingest.load_manifest", return_value=SimpleNamespace(), autospec=True),
        patch("api.routes.project_ingest.require_embedding_ready_for_ingest", autospec=True),
        patch(
            "api.jobs.ingest_checkpoints.load_ingest_checkpoint",
            return_value={
                "project_id": "proj-1",
                "org_id": "org-a",
                "remaining_paths": ["/tmp/a.txt"],
                "payload": {},
            },
            autospec=True,
        ),
        patch("api.jobs.ingest_checkpoints.clear_ingest_checkpoint", clear_chk),
        patch("api.jobs.ingest_checkpoints.clear_ingest_pause", clear_pause),
        patch(
            "api.services.ingest_start.dispatch_project_ingest_start",
            side_effect=HTTPException(status_code=503, detail="worker unavailable"),
            autospec=True,
        ),
    ):
        with pytest.raises(HTTPException) as exc:
            resume_project_ingest(project_id="proj-1", scope=scope, job_id="job-1")
        assert exc.value.status_code == 503
        clear_chk.assert_not_called()
        clear_pause.assert_called_once_with("proj-1", org_id="org-a")


def test_reindex_required_maps_org_isolation_error_to_403() -> None:
    from api.routes.org_ingest_ops import get_project_reindex_required

    with patch(
        "local_rag.org.isolation.assert_project_in_org",
        side_effect=OrgIsolationError("project not in org"),
        autospec=True,
    ):
        with pytest.raises(HTTPException) as exc:
            get_project_reindex_required(org_id="org-b", project_id="proj-a")
        assert exc.value.status_code == 403
