"""Preview uses the same chunk path as ingest."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from local_rag.project.preview import preview_file_chunks


def test_preview_uses_process_file_chunks(tmp_path: Path) -> None:
    sample = tmp_path / "note.txt"
    sample.write_text("hello world", encoding="utf-8")
    payloads = [
        {
            "rerank_text": "Passage one text here.",
            "heading": "Section A",
        },
    ]
    with patch("local_rag.project.preview._process_file_chunks", return_value=payloads):
        previews = preview_file_chunks(sample, max_chunks=3)
    assert len(previews) == 1
    assert previews[0]["source"] == "note.txt"
    assert previews[0]["passage"] == "Passage one text here."
    assert previews[0]["heading"] == "Section A"
    assert "parent_text" not in previews[0]
