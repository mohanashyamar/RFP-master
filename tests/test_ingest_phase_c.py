"""Phase C ingest: config fingerprint invalidates file-level skip cache."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from local_rag.ingest.file_state import (
    INGEST_STATE_VERSION,
    load_file_hashes,
    save_file_hashes,
    should_skip_unchanged_file,
)
from local_rag.ingest.ingest_config_fingerprint import ingest_config_fingerprint


def test_save_writes_config_fingerprint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project_dir = tmp_path / "demo"
    project_dir.mkdir()
    monkeypatch.setattr(
        "local_rag.project.loader.project_dir",
        lambda _pid: project_dir,
    )
    fp = ingest_config_fingerprint()
    save_file_hashes("demo", {"a.txt": "hash1"}, allow_legacy=True)
    raw = json.loads((project_dir / "ingest_state.json").read_text(encoding="utf-8"))
    assert raw["version"] == INGEST_STATE_VERSION
    assert raw["ingest_config_fingerprint"] == fp
    assert raw["hashes"]["a.txt"] == "hash1"


def test_stale_fingerprint_disables_skip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project_dir = tmp_path / "demo"
    project_dir.mkdir()
    monkeypatch.setattr(
        "local_rag.project.loader.project_dir",
        lambda _pid: project_dir,
    )
    state_path = project_dir / "ingest_state.json"
    state_path.write_text(
        json.dumps(
            {
                "version": INGEST_STATE_VERSION,
                "ingest_config_fingerprint": "stale-fingerprint",
                "hashes": {"doc.txt": "abc"},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    assert load_file_hashes("demo", allow_legacy=True) == {}
    assert not should_skip_unchanged_file(
        "demo",
        "doc.txt",
        "abc",
        clean_first=False,
        allow_legacy=True,
    )


def test_matching_fingerprint_allows_skip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project_dir = tmp_path / "demo"
    project_dir.mkdir()
    monkeypatch.setattr(
        "local_rag.project.loader.project_dir",
        lambda _pid: project_dir,
    )
    save_file_hashes("demo", {"doc.txt": "abc"}, allow_legacy=True)
    assert should_skip_unchanged_file(
        "demo",
        "doc.txt",
        "abc",
        clean_first=False,
        allow_legacy=True,
    )


def test_fingerprint_changes_when_chunk_size_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dataclasses import replace

    from local_rag.runtime_config.access import active_rag_config

    base = ingest_config_fingerprint()
    cfg = active_rag_config()
    altered = replace(cfg.ingest, chunk_size_tokens=cfg.ingest.chunk_size_tokens + 1)
    altered_cfg = replace(cfg, ingest=altered)
    assert ingest_config_fingerprint(altered_cfg) != base
