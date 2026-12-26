"""Regression tests for second-pass ingestion pipeline hardening fixes."""

from __future__ import annotations

import inspect
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest


def test_p1_1_clear_pause_on_fresh_start_and_worker_terminal_status() -> None:
    """Fresh ingest start and terminal non-paused worker outcomes must clear stale pause flags."""
    route_src = Path("api/routes/project_ingest.py").read_text(encoding="utf-8")
    assert "clear_ingest_pause(project_id, org_id=org_id)" in route_src

    worker_src = Path("api/workers/ingest_worker.py").read_text(encoding="utf-8")
    assert 'if record.status in {"done", "partial", "cancelled", "error"}:' in worker_src
    assert "clear_ingest_pause(record.namespace, org_id=record.org_id)" in worker_src


def test_p1_2_partial_ingest_keeps_failed_staged_files(tmp_path: Path) -> None:
    """On partial ingest, succeeded staged files are unlinked while failed staged files are kept."""
    from api.ingest.job_lifecycle import finalize_ingest_job

    ok_file = tmp_path / "good.txt"
    bad_file = tmp_path / "broken.pdf"
    ok_file.write_text("ok", encoding="utf-8")
    bad_file.write_text("bad", encoding="utf-8")

    job: dict = {
        "file_outcomes": [
            {"path": str(ok_file), "status": "indexed"},
            {"path": str(bad_file), "status": "failed", "error": "corrupt"},
        ]
    }
    lock = threading.Lock()
    finalize_ingest_job(
        job,
        lock,
        "partial",
        [str(ok_file), str(bad_file)],
        on_success=None,
    )
    assert not ok_file.exists()
    assert bad_file.exists()


def test_p1_3_connector_sync_keeps_cursor_on_error_and_prunes_on_full_sync(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Connector sync must not advance cursor when errors occur and must prune unseen docs on full_sync."""
    from local_rag.connectors.base import ConnectorDocument, SyncCursor
    from local_rag.connectors import sync_engine

    prev_cursor = SyncCursor(value="prev-cursor")
    next_cursor = SyncCursor(value="next-cursor")
    fake_runtime_cfg = SimpleNamespace(credentials={}, cursor=prev_cursor)

    monkeypatch.setattr(sync_engine, "get_connector_runtime_config", lambda **_: fake_runtime_cfg)
    monkeypatch.setattr(sync_engine, "_connector_upload_path", lambda _p, _c, name: tmp_path / name)
    monkeypatch.setattr(sync_engine, "list_synced_items_map", lambda **_: {
        "ext-1": {"doc_name": "doc1.md", "content_hash": "h1", "acl": {}},
        "ext-stale": {"doc_name": "stale.md", "content_hash": "h2", "acl": {}},
    })
    deleted_ids: list[str] = []
    monkeypatch.setattr(sync_engine, "delete_synced_item", lambda **kw: deleted_ids.append(kw["external_id"]))
    monkeypatch.setattr(sync_engine, "upsert_synced_item", lambda **_: None)
    monkeypatch.setattr(sync_engine, "_apply_bm25_upsert_and_deletes", lambda **_: None)
    monkeypatch.setattr("local_rag.connectors.sync_dense.apply_dense_upsert_and_deletes", lambda **_: 0)
    monkeypatch.setattr("local_rag.connectors.sync_lock.connector_sync_lock", lambda **_: _NullCtx())

    captured_state: dict = {}
    monkeypatch.setattr(sync_engine, "update_connector_sync_state", lambda **kw: captured_state.update(kw))
    monkeypatch.setattr(sync_engine, "record_sync_run", lambda **kw: kw)

    class FakeConn:
        def fetch_changes(self, *, cursor, full_sync):
            return (
                [
                    ConnectorDocument(
                        external_id="ext-1",
                        title="Doc 1",
                        content="hello",
                        content_hash="h1-new",
                    )
                ],
                next_cursor,
            )

        def close(self):
            pass

    # Full sync with no errors -> prunes ext-stale and advances cursor
    res = sync_engine.run_connector_sync(
        org_id="org-1",
        project_id="proj-1",
        connector_id="conn-1",
        full_sync=True,
        connector_override=FakeConn(),  # type: ignore[arg-type]
    )
    assert "ext-stale" in deleted_ids
    assert res["items_deleted"] >= 1
    assert captured_state["cursor"] == next_cursor

    # Error during BM25 write -> rolls back dense rows, records error, keeps prev_cursor
    rollback_called: list[int] = []
    monkeypatch.setattr(
        "local_rag.connectors.sync_dense.rollback_dense_rows",
        lambda **kw: rollback_called.append(len(kw["added_rows"])),
    )
    monkeypatch.setattr(
        sync_engine,
        "_apply_bm25_upsert_and_deletes",
        lambda **_: (_ for _ in ()).throw(RuntimeError("bm25 disk full")),
    )
    captured_state.clear()
    res_err = sync_engine.run_connector_sync(
        org_id="org-1",
        project_id="proj-1",
        connector_id="conn-1",
        full_sync=False,
        connector_override=FakeConn(),  # type: ignore[arg-type]
    )
    assert rollback_called
    assert res_err["status"] == "failed"
    assert captured_state["cursor"] == prev_cursor


class _NullCtx:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_p1_4_and_prod_gap_2_upload_cleanup_and_dotfile_ignore(tmp_path: Path) -> None:
    """project_ingest unlinks reserved dest on BaseException and ignores dotfiles in staged bytes."""
    from api.services.project_ingest_ops import existing_staged_bytes

    (tmp_path / ".upload.lock").write_bytes(b"x" * 500)
    (tmp_path / ".doc.tmp").write_bytes(b"y" * 500)
    (tmp_path / "real.txt").write_bytes(b"z" * 120)
    assert existing_staged_bytes(tmp_path) == 120

    route_src = Path("api/routes/project_ingest.py").read_text(encoding="utf-8")
    assert "fcntl.flock" in route_src
    assert "except BaseException:" in route_src


def test_p2_5_oversized_file_recorded_as_failed_and_pool_helpers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Oversized files are recorded in stats.failed_files and worker pool terminates children."""
    from local_rag.ingest.build_db_pool_helpers import parse_file_timeout_seconds, terminate_pool_processes
    from local_rag.ingest.build_db_run import _collect_staged_parse_queue
    from local_rag.ingest.build_db_run import IngestRunStats

    monkeypatch.setenv("INGEST_PARSE_FILE_TIMEOUT_SECONDS", "45")
    assert parse_file_timeout_seconds() == 45.0

    fake_proc = MagicMock()
    fake_proc.is_alive.return_value = True
    fake_exec = SimpleNamespace(_processes={1: fake_proc})
    terminate_pool_processes(fake_exec)  # type: ignore[arg-type]
    fake_proc.terminate.assert_called_once()

    big = tmp_path / "huge.pdf"
    big.write_bytes(b"0" * 10)
    stats = IngestRunStats()
    tracker = SimpleNamespace(project_id="proj-1", org_id="org-1")
    with patch("local_rag.ingest.build_db_run.check_file_size_limit", return_value="huge.pdf exceeds limit"):
        queue = _collect_staged_parse_queue(
            stats,
            [big],
            collection=None,
            hash_tracker=tracker,  # type: ignore[arg-type]
            clean_first=False,
            staging_roots=[tmp_path],
            on_note=None,
        )
    assert queue == []
    assert len(stats.failed_files) == 1
    assert any(o.get("status") == "failed" for o in stats.file_outcomes)


def test_p2_6_org_quota_uses_pooled_redis_client(monkeypatch: pytest.MonkeyPatch) -> None:
    """org_quota._redis_client reuses local_rag.db.redis_client.get_redis_client."""
    from local_rag.ingest import org_quota

    sentinel = object()
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setattr("local_rag.db.redis_client.get_redis_client", lambda: sentinel)
    assert org_quota._redis_client() is sentinel


def test_p2_7_sync_dense_deletes_fallback_before_upsert_and_checks_dims(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """fallback_delete_sources runs before upsert_batch so newly upserted rows are not deleted."""
    from local_rag.connectors import sync_dense

    events: list[str] = []

    class FakeStore:
        def delete_by_source(self, source: str, **kw) -> int:
            events.append(f"delete:{source}")
            return 1

        def upsert_batch(self, ids, docs, metas) -> None:
            events.append(f"upsert:{ids}")

    monkeypatch.setattr(sync_dense, "_open_store", lambda org_id, project_id: FakeStore())
    sync_dense.apply_dense_upsert_and_deletes(
        org_id="org-1",
        project_id="proj-1",
        removed_doc_names={"doc.md"},
        added_rows=[("id-1", "hello", {"source": "doc.md"})],
    )
    assert events == ["delete:doc.md", "upsert:['id-1']"]

    src = Path("src/local_rag/connectors/sync_dense.py").read_text(encoding="utf-8")
    assert "assert_dense_store_dimension_compatible" in src


def test_p2_8_worker_signal_order_and_non_redis_checkpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    """Signal handlers register before _wait_for_embedding_server; checkpoints fall back in-process."""
    from api.jobs import ingest_checkpoints
    from api.workers import ingest_worker

    main_src = inspect.getsource(ingest_worker.main)
    assert main_src.index("signal.SIGTERM") < main_src.index("_wait_for_embedding_server()")

    monkeypatch.delenv("REDIS_URL", raising=False)
    ingest_checkpoints.save_ingest_checkpoint(
        "job-local-1",
        namespace="proj-1",
        org_id="org-1",
        project_id="proj-1",
        completed_paths=["a.txt"],
        remaining_paths=["b.txt"],
        payload={},
    )
    loaded = ingest_checkpoints.load_ingest_checkpoint("job-local-1")
    assert loaded is not None
    assert loaded["remaining_paths"] == ["b.txt"]
    ingest_checkpoints.clear_ingest_checkpoint("job-local-1")
    assert ingest_checkpoints.load_ingest_checkpoint("job-local-1") is None


def test_p2_9_utf16_text_and_csv_accepted_while_binary_rejected(tmp_path: Path) -> None:
    """UTF-16 LE/BE BOM text/CSV files pass validation while raw binary with NUL bytes is rejected."""
    from api.services.upload_validation import text_binary_payload_reason

    utf16_le = tmp_path / "report.csv"
    utf16_le.write_bytes("col1,col2\nval1,val2\n".encode("utf-16"))
    assert text_binary_payload_reason(utf16_le) is None

    utf16_be = tmp_path / "notes.txt"
    utf16_be.write_bytes(b"\xfe\xff" + "Hello UTF-16 BE".encode("utf-16-be"))
    assert text_binary_payload_reason(utf16_be) is None

    binary_fake = tmp_path / "evil.txt"
    binary_fake.write_bytes(b"\x7fELF\x00\x01\x02\x03")
    assert text_binary_payload_reason(binary_fake) is not None


def test_staged_parse_pool_timeout_records_unexecuted_subsequent_batches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FuturesTimeoutError in batch 1 must also record unexecuted files in later batches as failed."""
    from concurrent.futures import TimeoutError as FuturesTimeoutError
    from types import SimpleNamespace
    from local_rag.ingest import build_db_run
    from local_rag.ingest.build_db_run import IngestRunStats

    files = [tmp_path / f"doc_{i}.txt" for i in range(4)]
    for f in files:
        f.write_text("sample content", encoding="utf-8")

    class _FakeFuture:
        def __init__(self) -> None:
            self.cancelled = False

        def cancel(self) -> bool:
            self.cancelled = True
            return True

    class _FakePool:
        def __init__(self, *args, **kwargs) -> None:
            self._processes = {}

        def submit(self, fn, *args, **kwargs):
            return _FakeFuture()

        def shutdown(self, wait: bool = True, cancel_futures: bool = False) -> None:
            return None

    monkeypatch.setattr(build_db_run, "ProcessPoolExecutor", _FakePool)
    monkeypatch.setattr(build_db_run, "_terminate_pool_processes", lambda executor: None)
    monkeypatch.setattr(
        build_db_run,
        "as_completed",
        lambda futures, timeout=None: (_ for _ in ()).throw(FuturesTimeoutError()),
    )

    stats = IngestRunStats()
    stats.total_files = len(files)
    monkeypatch.setattr(build_db_run, "_parse_file_timeout_seconds", lambda: 5.0)
    ctx = SimpleNamespace(
        ingest_source="upload",
        cancel_token=None,
        on_progress=None,
        on_note=None,
        dry_run=True,
        staging_roots=[tmp_path],
        hash_tracker=SimpleNamespace(project_id=None, remove_keys=lambda keys: None),
    )
    # worker_count=1 -> batch_size=2 -> batch 1 has files[0..1], batch 2 has files[2..3]
    build_db_run._run_staged_parse_pool(
        stats,
        files,
        {str(p): p for p in files},
        len(files),
        1,
        None,
        None,
        ctx,
    )

    assert len(stats.failed_files) == 4
    assert set(stats.failed_files) == {"doc_0.txt", "doc_1.txt", "doc_2.txt", "doc_3.txt"}
    assert len(stats.errors) == 4
    assert len(stats.file_outcomes) == 4
