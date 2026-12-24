"""Project ingest upload enforces MAX_UPLOAD_BYTES (tests use KB-scale limits only)."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import UploadFile

from api import ingest_contract
from api.deps.org_scope import ProjectOrgScope


def test_upload_too_large_detail_returns_message() -> None:
    with patch.object(ingest_contract, "MAX_UPLOAD_BYTES", 1024):
        detail = ingest_contract.upload_too_large_detail(1025)
    assert detail is not None
    assert "File too large" in detail


def test_upload_too_large_detail_within_limit_returns_none() -> None:
    with patch.object(ingest_contract, "MAX_UPLOAD_BYTES", 1024):
        assert ingest_contract.upload_too_large_detail(1024) is None


@pytest.mark.anyio
async def test_upload_project_files_stages_under_project_uploads(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from api.routes import project_ingest

    uploads = tmp_path / "uploads"
    monkeypatch.setattr(project_ingest, "project_uploads_dir", lambda _project_id: uploads)
    monkeypatch.setattr(project_ingest, "load_manifest", lambda _pid: object())
    ns_job = {"running": False}
    monkeypatch.setattr(
        project_ingest.job_store,
        "namespace",
        lambda _ns: (ns_job, __import__("threading").Lock()),
    )
    file = UploadFile(filename="doc.txt", file=BytesIO(b"hello world"))
    scope = ProjectOrgScope(project_id="alpha-kb", org_id="org-a")
    result = await project_ingest.upload_project_files(
        project_id="alpha-kb",
        scope=scope,
        files=[file],
    )
    assert len(result["files"]) == 1
    assert (uploads / "doc.txt").is_file()


def test_list_project_ingest_files_uses_project_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from api.routes import project_ingest

    uploads = tmp_path / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(project_ingest, "load_manifest", lambda _pid: object())
    monkeypatch.setattr(
        project_ingest,
        "list_ingest_files",
        lambda path, project_id=None: {
            "files": [{"name": "doc.txt", "path": str(path / "doc.txt"), "project_id": project_id}],
        },
    )
    monkeypatch.setattr(project_ingest, "project_uploads_dir", lambda _pid: uploads)
    scope = ProjectOrgScope(project_id="alpha-kb", org_id="org-a")
    result = project_ingest.list_project_ingest_files(project_id="alpha-kb", scope=scope)
    assert result["files"][0]["name"] == "doc.txt"
