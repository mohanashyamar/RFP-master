"""Phase A ingest improvements: sweep defaults and doc_hash duplicate warnings."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from api.ingest_contract import StartRequest
from local_rag.ingest.build_db_run import IngestRunStats, _ingest_single_file
from local_rag.ingest.doc_hash_catalog import (
    doc_hash_duplicate_warning,
    indexed_sources_for_doc_hash,
)
from local_rag.ingest.file_state import FileHashTracker


def test_start_request_defaults_sweep_on() -> None:
    req = StartRequest()
    assert req.sweep_removed_sources is True


def test_indexed_sources_for_doc_hash_chroma() -> None:
    collection = MagicMock()
    collection.get.return_value = {
        "ids": ["c1"],
        "metadatas": [{"source": "abc.pdf", "doc_hash": "hash1"}],
    }
    sources = indexed_sources_for_doc_hash(collection, "hash1", exclude_source="xyz.pdf")
    assert sources == ["abc.pdf"]


def test_doc_hash_duplicate_warning_message() -> None:
    msg = doc_hash_duplicate_warning("xyz.pdf", ["abc.pdf"])
    assert msg is not None
    assert "xyz.pdf" in msg
    assert "abc.pdf" in msg


def test_ingest_invokes_doc_hash_reconcile(tmp_path: Path) -> None:
    staged = tmp_path / "xyz.pdf"
    staged.write_bytes(b"same-content")
    collection = MagicMock()
    stats = IngestRunStats()
    tracker = FileHashTracker("demo", org_id="org-a")

    with patch("local_rag.ingest.build_db_run.file_hash", return_value="digest"), patch(
        "local_rag.ingest.build_db_run._reconcile_doc_hash_rename",
    ) as reconcile_mock, patch(
        "local_rag.ingest.chunking.parse_file_chunks_with_quarantine",
        return_value=([], 0),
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
            on_note=None,
        )

    reconcile_mock.assert_called_once()
