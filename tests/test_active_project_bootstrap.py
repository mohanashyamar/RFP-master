"""Active project pointer must drive MCP/API runtime paths."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from local_rag.project.bootstrap import apply_active_project_to_runtime
from local_rag.project.manifest import new_project_manifest


def test_bootstrap_loads_active_project_paths(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    projects = tmp_path / "projects"
    projects.mkdir()
    pid = "demo-kb"
    proj_dir = projects / pid
    proj_dir.mkdir()
    (projects / ".active_project").write_text(pid, encoding="utf-8")
    manifest = new_project_manifest(pid, display_name="Demo")
    manifest.index["path"] = f"projects/{pid}/vector_db"
    manifest.index["collection"] = "demo_kb"
    from local_rag.project.loader import save_manifest
    monkeypatch.setattr(
        "local_rag.project.context._active_file",
        lambda: projects / ".active_project",
    )
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    save_manifest(manifest)
    with monkeypatch.context() as m:
        m.delenv("COLLECTION_NAME", raising=False)
        from local_rag import config
        from local_rag.runtime_config.state import set_active_manifest
        set_active_manifest(None)
        config.reload_runtime_config()
        applied = apply_active_project_to_runtime()
    assert applied == pid
    from local_rag import config
    assert config.COLLECTION_NAME == "demo_kb"
    assert str(config.VECTOR_DB_PATH).replace("\\", "/").endswith("projects/demo-kb/vector_db")
