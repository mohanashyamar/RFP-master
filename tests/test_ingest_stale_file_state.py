"""Re-ingest when ingest_state says unchanged but Chroma has no chunks for that source."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from local_rag.ingest.build_db_run import IngestRunStats, _ingest_single_file
from local_rag.ingest.file_state import FileHashTracker


def test_stale_ingest_state_forces_reparse(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("INGEST_STREAMING_CHUNKS", "false")
    staged = tmp_path / "doc.txt"
    staged.write_text("hello", encoding="utf-8")
    collection = MagicMock()
    stats = IngestRunStats()
    tracker = FileHashTracker("demo-project", org_id="org-a")
    tracker.record("doc.txt", "deadbeef")

    with patch(
        "local_rag.ingest.build_db_run._file_has_indexed_chunks",
        return_value=False,
    ), patch(
        "local_rag.ingest.chunking.parse_file_chunks_with_quarantine",
        return_value=([], 0, 0),
    ) as parse_mock:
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
        )

    assert stats.unchanged == 0
    parse_mock.assert_called_once()
