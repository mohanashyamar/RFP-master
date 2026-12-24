"""Local folder connector staging."""

from __future__ import annotations

from pathlib import Path

from local_rag.ingest.connectors.local_folder import stage_folder_to_staging


def test_stage_folder_to_staging_copies_supported_files(tmp_path: Path) -> None:
    source = tmp_path / "source"
    staging = tmp_path / "staging"
    source.mkdir()
    (source / "a.txt").write_text("hello", encoding="utf-8")
    (source / "skip.exe").write_bytes(b"\x00")
    sub = source / "nested"
    sub.mkdir()
    (sub / "b.md").write_text("# Title", encoding="utf-8")

    staged = stage_folder_to_staging(source, staging)
    assert len(staged) == 2
    assert (staging / "a.txt").is_file()
    assert (staging / "nested" / "b.md").is_file()
