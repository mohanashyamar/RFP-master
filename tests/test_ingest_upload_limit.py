"""Product ingest upload enforces MAX_UPLOAD_BYTES (tests use KB-scale limits only)."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import UploadFile

from api.routes import ingest


def test_upload_too_large_detail_returns_message() -> None:
    with patch.object(ingest, "MAX_UPLOAD_BYTES", 1024):
        detail = ingest._upload_too_large_detail(1025)
    assert detail is not None
    assert "File too large" in detail


def test_upload_too_large_detail_within_limit_returns_none() -> None:
    with patch.object(ingest, "MAX_UPLOAD_BYTES", 1024):
        assert ingest._upload_too_large_detail(1024) is None


@pytest.mark.anyio
async def test_upload_files_uses_project_id_query_param(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, str | None] = {}
    uploads = tmp_path / "uploads"

    def fake_uploads_dir(project_id: str | None = None):
        captured["project_id"] = project_id
        uploads.mkdir(parents=True, exist_ok=True)
        return uploads

    monkeypatch.setattr(ingest, "_uploads_dir", fake_uploads_dir)
    monkeypatch.setattr(ingest, "_assert_project_access", lambda project_id, _org_id: project_id)
    file = UploadFile(filename="doc.txt", file=BytesIO(b"hello world"))
    result = await ingest.upload_files(files=[file], project_id="alpha-kb", org_id="org-a")
    assert captured["project_id"] == "alpha-kb"
    assert result["staged_count"] == 1
    assert (uploads / "doc.txt").is_file()


def test_list_files_uses_project_id_query_param(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    uploads = tmp_path / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(ingest, "_uploads_dir", lambda project_id=None: uploads)
    monkeypatch.setattr(
        ingest,
        "list_ingest_files",
        lambda path, project_id=None: {
            "files": [{"name": "doc.txt", "path": str(path / "doc.txt"), "project_id": project_id}],
        },
    )
    monkeypatch.setattr(ingest, "_assert_project_access", lambda project_id, _org_id: project_id)
    result = ingest.list_files(project_id="alpha-kb", org_id="org-a")
    assert result["files"][0]["name"] == "doc.txt"
