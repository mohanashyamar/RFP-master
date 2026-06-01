"""Upload catalog must not list the same filename as indexed and pending."""

from __future__ import annotations

from pathlib import Path

from local_rag.index.source_catalog import list_upload_catalog


def test_indexed_file_not_also_pending(tmp_path: Path) -> None:
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    name = "Working Doc Feb 19th Attachment C- 2024 Offshore Operations Partner RFP Response Template.xlsx"
    staged = uploads / name
    staged.write_bytes(b"fake-xlsx-content")

    full_hash = __import__("hashlib").sha256(staged.read_bytes()).hexdigest()
    indexed_sources = {
        name: {"doc_hash": full_hash, "chunk_count": 64},
    }

    result = list_upload_catalog(
        uploads,
        indexed_sources=indexed_sources,
        indexed_hashes={full_hash},
    )

    names = [row["name"] for row in result["files"]]
    assert names.count(name) == 1
    assert result["files"][0]["status"] == "indexed"
    assert result["files"][0]["chunk_count"] == 64
    assert not staged.exists()
