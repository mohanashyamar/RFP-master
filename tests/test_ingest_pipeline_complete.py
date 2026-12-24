"""Iteration 1 ingest pipeline completeness probes."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from api.ingest_runtime import run_ingest_job_inprocess
from local_rag.ingest.build_db_helpers import collect_source_files_with_skips
from local_rag.ingest.connectors.local_folder import stage_folder_to_staging
from local_rag.ingest.errors import IngestBusy
from local_rag.ingest.file_state import load_file_hashes, save_file_hashes, should_skip_unchanged_file
from local_rag.ingest.limits import check_file_size_limit, max_ingest_file_bytes
from local_rag.ingest.source_key import ingest_source_key
from local_rag.ingest.types import IngestResult


def test_collect_source_files_reports_skipped_extensions(tmp_path: Path) -> None:
    good = tmp_path / "doc.txt"
    bad = tmp_path / "doc.exe"
    good.write_text("x", encoding="utf-8")
    bad.write_bytes(b"\x00")
    files, skipped = collect_source_files_with_skips(
        [str(good), str(bad)],
        {".txt"},
    )
    assert len(files) == 1
    assert any("unsupported_extension" in s for s in skipped)


def test_ingest_source_key_distinct_keys_for_nested_basenames(tmp_path: Path) -> None:
    staging = tmp_path / "staging"
    file_a = staging / "team-a" / "report.pdf"
    file_b = staging / "team-b" / "report.pdf"
    file_a.parent.mkdir(parents=True)
    file_b.parent.mkdir(parents=True)
    file_a.write_bytes(b"a")
    file_b.write_bytes(b"b")
    keys = {
        ingest_source_key(path, staging_roots=[staging])
        for path in (file_a, file_b)
    }
    assert keys == {"team-a/report.pdf", "team-b/report.pdf"}


def test_ingest_source_key_uses_staging_root(tmp_path: Path) -> None:
    staging = tmp_path / "staging"
    staging.mkdir()
    nested = staging / "team" / "a.txt"
    nested.parent.mkdir(parents=True)
    nested.write_text("hi", encoding="utf-8")
    key = ingest_source_key(nested, staging_roots=[staging])
    assert key == "team/a.txt"


def test_stage_folder_preserves_relative_paths(tmp_path: Path) -> None:
    source = tmp_path / "source"
    staging = tmp_path / "staging"
    (source / "a").mkdir(parents=True)
    (source / "b").mkdir(parents=True)
    (source / "a" / "one.txt").write_text("1", encoding="utf-8")
    (source / "b" / "one.txt").write_text("2", encoding="utf-8")
    staged = stage_folder_to_staging(source, staging)
    assert len(staged) == 2
    keys = {ingest_source_key(p, staging_roots=[staging]) for p in staged}
    assert keys == {"a/one.txt", "b/one.txt"}


def test_file_skip_uses_ingest_state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    projects = tmp_path / "projects"
    projects.mkdir()
    proj = projects / "demo"
    proj.mkdir()
    (proj / "kb.project.yaml").write_text(
        "schema_version: 1\nproject_id: demo\ndisplay_name: Demo\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: projects / "_workspace")
    save_file_hashes("demo", {"docs/a.txt": "abc123"}, org_id="org-a")
    assert should_skip_unchanged_file(
        "demo", "docs/a.txt", "abc123", org_id="org-a", clean_first=False
    )
    assert not should_skip_unchanged_file(
        "demo", "docs/a.txt", "changed", org_id="org-a", clean_first=False
    )
    state = load_file_hashes("demo", org_id="org-a")
    assert state["docs/a.txt"] == "abc123"


def test_check_file_size_limit() -> None:
    big = MagicMock()
    big.name = "big.bin"
    big.stat.return_value.st_size = max_ingest_file_bytes() + 1
    msg = check_file_size_limit(big)
    assert msg is not None
    assert "too large" in msg


def test_inprocess_job_does_not_double_lock() -> None:
    job = {"running": False, "status": "idle", "logs": [], "progress": None, "started_at": None, "finished_at": None}
    lock = __import__("threading").Lock()
    expected = IngestResult(added=1, deleted=0, unchanged=0, quarantined=0, errors=[], elapsed_ms=1.0)

    with patch("api.ingest_runtime._run_pipeline_sync", return_value=expected) as mocked:
        run_ingest_job_inprocess(
            job=job,
            lock=lock,
            staged_paths=["/tmp/a.txt"],
            clean_first=False,
            formats=None,
            on_success=None,
            project_id="demo",
            phase="test",
        )
    mocked.assert_called_once()
    assert job["status"] == "done"


def test_inprocess_job_surfaces_ingest_busy() -> None:
    job = {"running": False, "status": "idle", "logs": [], "progress": None, "started_at": None, "finished_at": None}
    lock = __import__("threading").Lock()

    with patch("api.ingest_runtime._run_pipeline_sync", side_effect=IngestBusy("busy")):
        run_ingest_job_inprocess(
            job=job,
            lock=lock,
            staged_paths=["/tmp/a.txt"],
            clean_first=False,
            formats=None,
            on_success=None,
            project_id="demo",
            phase="test",
        )
    assert job["status"] == "error"
    assert any("busy" in line.lower() for line in job["logs"])
