"""Upload file list must use the requested collection's index, not the active project."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from api.ingest_runtime import list_ingest_files


def test_list_ingest_files_uses_project_index(tmp_path: Path) -> None:
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    rfp_xlsx = "Working Doc Feb 19th Attachment C- 2024 Offshore Operations Partner RFP Response Template.xlsx"
    project_sources = {
        rfp_xlsx: {"doc_hash": "abc", "chunk_count": 8},
    }
    active_sources = {
        "Flagship Blog Rewritten.pdf": {"doc_hash": "def", "chunk_count": 8},
    }

    with patch(
        "local_rag.index.source_catalog.project_indexed_sources",
        side_effect=lambda pid: (project_sources, {"abc"}) if pid == "proposals" else (active_sources, {"def"}),
    ), patch(
        "local_rag.index.source_catalog._load_indexed_sources_from_vectorstore",
        return_value=(active_sources, {"def"}),
    ):
        result = list_ingest_files(uploads, project_id="proposals")

    names = [entry["name"] for entry in result["files"]]
    assert rfp_xlsx in names
    assert "Flagship Blog Rewritten.pdf" not in names


def test_list_ingest_files_without_project_uses_empty_catalog_fallback(tmp_path: Path) -> None:
    uploads = tmp_path / "uploads"
    uploads.mkdir()

    with patch(
        "local_rag.index.source_catalog.project_indexed_sources",
    ) as project_fn, patch(
        "local_rag.index.source_catalog._load_indexed_sources_from_vectorstore",
        return_value=({}, set()),
    ):
        result = list_ingest_files(uploads)

    project_fn.assert_not_called()
    names = [entry["name"] for entry in result["files"]]
    assert "Flagship Blog Rewritten.pdf" not in names
