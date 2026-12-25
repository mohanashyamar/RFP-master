"""Phase B ingest: document registry and doc_hash rename reconciliation."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from local_rag.db.ingest_document_store import (
    list_active_by_doc_hash,
    register_ingested_document,
    soft_delete_by_source_keys,
)
from local_rag.ingest.build_db_run import IngestRunStats, _ingest_single_file
from local_rag.ingest.doc_hash_reconcile import reconcile_doc_hash_rename
from local_rag.ingest.file_state import FileHashTracker
from local_rag.ingest.source_removal import remove_chunks_for_source


def test_remove_chunks_for_source_deletes_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ACTIVE_VECTOR_BACKEND", "chroma")
    collection = MagicMock()
    with patch(
        "local_rag.ingest.source_removal.existing_chunks_for_source",
        return_value=(["c1", "c2"], [{}, {}]),
        autospec=True,
    ):
        deleted, ids = remove_chunks_for_source(collection, "old.pdf")
    assert deleted == 2
    assert ids == ["c1", "c2"]
    collection.delete.assert_called_once_with(ids=["c1", "c2"])


def test_reconcile_removes_prior_source_chunks() -> None:
    collection = MagicMock()
    stats = IngestRunStats()
    tracker = FileHashTracker("lib1", org_id="org-a")
    tracker.record("abc.pdf", "hash1")
    notes: list[str] = []

    with patch(
        "local_rag.ingest.doc_hash_reconcile.indexed_sources_for_doc_hash",
        return_value=["abc.pdf"],
        autospec=True,
    ), patch(
        "local_rag.ingest.doc_hash_reconcile.list_active_by_doc_hash",
        return_value=[],
        autospec=True,
    ), patch(
        "local_rag.ingest.doc_hash_reconcile.remove_chunks_for_source",
        return_value=(3, ["c1", "c2", "c3"]),
        autospec=True,
    ) as remove_mock, patch(
        "local_rag.ingest.doc_hash_reconcile.soft_delete_by_source_keys",
        return_value=1,
        autospec=True,
    ) as soft_delete_mock:
        reconcile_doc_hash_rename(
            collection,
            "xyz.pdf",
            "hash1",
            tracker,
            stats,
            dry_run=False,
            on_note=notes.append,
        )

    remove_mock.assert_called_once()
    soft_delete_mock.assert_called_once_with("org-a", "lib1", {"abc.pdf"})
    assert stats.deleted == 3
    assert "abc.pdf" not in tracker._state
    assert any("replaced prior index" in note for note in notes)


def test_ingest_single_file_reconciles_before_parse(tmp_path: Path) -> None:
    staged = tmp_path / "xyz.pdf"
    staged.write_bytes(b"content")
    collection = MagicMock()
    stats = IngestRunStats()
    tracker = FileHashTracker("demo", org_id="org-a")
    notes: list[str] = []

    with patch(
        "local_rag.ingest.build_db_run.file_hash",
        return_value="hash1",
        autospec=True,
    ), patch(
        "local_rag.ingest.build_db_run._reconcile_doc_hash_rename",
        autospec=True,
    ) as reconcile_mock, patch(
        "local_rag.ingest.chunking.parse_file_chunks_with_quarantine",
        return_value=([], 0),
        autospec=True,
    ):
        _ingest_single_file(
            stats,
            collection,
            MagicMock(),
            staged,
            ingested_at="2026-01-01T00:00:00Z",
            hash_tracker=tracker,
            clean_first=False,
            staging_roots=[tmp_path],
            cancel_token=None,
            dry_run=True,
            on_note=notes.append,
        )

    reconcile_mock.assert_called_once()


@pytest.mark.postgres
def test_register_ingested_document_round_trip() -> None:
    from local_rag.db.ingest_document_store import _registry_enabled

    if not _registry_enabled():
        pytest.skip("PROJECT_STORE=postgres and DATABASE_URL required for the ingest document registry")
    org_id = "test-org-b"
    project_id = "test-lib-b"
    soft_delete_by_source_keys(org_id, project_id, {"rename-a.pdf", "rename-b.pdf"})
    doc_id = register_ingested_document(org_id, project_id, "rename-a.pdf", "hash-renamed")
    assert doc_id
    rows = list_active_by_doc_hash(org_id, project_id, "hash-renamed", exclude_source="rename-b.pdf")
    assert len(rows) == 1
    assert rows[0].source_key == "rename-a.pdf"
    register_ingested_document(org_id, project_id, "rename-b.pdf", "hash-renamed")
    rows = list_active_by_doc_hash(org_id, project_id, "hash-renamed", exclude_source="rename-b.pdf")
    assert rows == []
    active = list_active_by_doc_hash(org_id, project_id, "hash-renamed")
    assert len(active) == 1
    assert active[0].source_key == "rename-b.pdf"
    soft_delete_by_source_keys(org_id, project_id, {"rename-b.pdf"})
