"""Org-scoped ingest_state must not leak skip decisions across organizations."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from local_rag.ingest.build_db_run import IngestRunStats, _ingest_single_file
from local_rag.ingest.file_state import (
    INGEST_STATE_VERSION,
    FileHashTracker,
    ingest_state_path,
    load_file_hashes,
    save_file_hashes,
    should_skip_unchanged_file,
)
from local_rag.ingest.ingest_config_fingerprint import ingest_config_fingerprint


def _write_legacy_state(path: Path, hashes: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "version": INGEST_STATE_VERSION,
                "ingest_config_fingerprint": ingest_config_fingerprint(),
                "hashes": hashes,
            },
            indent=2,
        ),
        encoding="utf-8",
    )


@pytest.fixture
def ingest_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    ws_root = tmp_path / "_workspace"
    ws_root.mkdir()
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws_root)
    monkeypatch.setattr(
        "local_rag.project.loader.project_dir",
        lambda pid: projects / pid,
    )
    return ws_root, projects


def test_org_b_does_not_inherit_org_a_skip_state(ingest_paths) -> None:
    _ws_root, _projects = ingest_paths
    digest = "same-bytes-hash"
    save_file_hashes("shared-lib", {"doc.txt": digest}, org_id="org-a")

    tracker_a = FileHashTracker("shared-lib", org_id="org-a")
    tracker_b = FileHashTracker("shared-lib", org_id="org-b")

    assert tracker_a.should_skip("doc.txt", digest, clean_first=False)
    assert not tracker_b.should_skip("doc.txt", digest, clean_first=False)
    assert load_file_hashes("shared-lib", org_id="org-b") == {}


def test_lazy_migration_from_legacy_project_path(ingest_paths) -> None:
    _ws_root, projects = ingest_paths
    project_dir = projects / "legacy-lib"
    project_dir.mkdir(parents=True)
    _write_legacy_state(project_dir / "ingest_state.json", {"old.txt": "abc123"})

    loaded = load_file_hashes("legacy-lib", org_id="org-a")
    assert loaded == {"old.txt": "abc123"}

    org_path = ingest_state_path("legacy-lib", org_id="org-a")
    assert org_path.is_file()
    assert load_file_hashes("legacy-lib", org_id="org-a") == {"old.txt": "abc123"}
    assert (project_dir / "ingest_state.json").is_file()


def test_clean_first_clears_only_target_org_state(ingest_paths) -> None:
    _ws_root, _projects = ingest_paths
    save_file_hashes("lib1", {"a.txt": "h1"}, org_id="org-a")
    save_file_hashes("lib1", {"a.txt": "h1"}, org_id="org-b")

    save_file_hashes("lib1", {}, org_id="org-a")

    assert load_file_hashes("lib1", org_id="org-a") == {}
    assert load_file_hashes("lib1", org_id="org-b") == {"a.txt": "h1"}


def test_stale_org_state_forces_reparse_with_empty_index(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("INGEST_STREAMING_CHUNKS", "false")
    staged = tmp_path / "doc.txt"
    staged.write_text("hello", encoding="utf-8")
    collection = MagicMock()
    stats = IngestRunStats()
    tracker = FileHashTracker("demo-lib", org_id="org-a")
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


def test_should_skip_uses_org_scoped_hashes(ingest_paths) -> None:
    _ws_root, _projects = ingest_paths
    save_file_hashes("p", {"x.txt": "digest"}, org_id="org-x")
    assert should_skip_unchanged_file(
        "p",
        "x.txt",
        "digest",
        org_id="org-x",
        clean_first=False,
    )
    assert not should_skip_unchanged_file(
        "p",
        "x.txt",
        "digest",
        org_id="org-y",
        clean_first=False,
    )
