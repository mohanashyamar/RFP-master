"""Tests for library design snapshot storage."""

from __future__ import annotations

import pytest

from local_rag.design.loader import default_library_design, save_library_design
from local_rag.design.snapshots import (
    create_library_design_snapshot,
    get_library_design_snapshot,
    list_library_design_snapshots,
)


@pytest.fixture
def project_id(tmp_path, monkeypatch):
    pid = "snap-test-lib"
    root = tmp_path / "projects" / pid
    root.mkdir(parents=True)
    monkeypatch.setenv("LOCAL_RAG_PROJECTS_ROOT", str(tmp_path / "projects"))
    monkeypatch.setattr(
        "local_rag.runtime_config.paths.active_project_root",
        lambda: tmp_path,
    )
    design = default_library_design(pid)
    save_library_design(design)
    return pid


def test_create_and_list_snapshots(project_id: str) -> None:
    design = default_library_design(project_id)
    design.blocks["chunk"]["chunk_tokens"] = 256
    meta = create_library_design_snapshot(project_id, design.to_dict(), name="before-change")
    assert meta["snapshot_id"]
    listed = list_library_design_snapshots(project_id)
    assert any(row["snapshot_id"] == meta["snapshot_id"] for row in listed)


def test_get_snapshot_round_trip(project_id: str) -> None:
    design = default_library_design(project_id)
    design.blocks["retrieve"]["hybrid"] = False
    meta = create_library_design_snapshot(project_id, design.to_dict(), name="hybrid-off")
    record = get_library_design_snapshot(project_id, meta["snapshot_id"])
    assert record is not None
    assert record["design"]["blocks"]["retrieve"]["hybrid"] is False


def test_prune_keeps_latest_fifty(project_id: str) -> None:
    design = default_library_design(project_id)
    for i in range(55):
        create_library_design_snapshot(project_id, design.to_dict(), name=f"s{i}")
    listed = list_library_design_snapshots(project_id)
    assert len(listed) <= 50
