"""PROJECT_ROOT reload updates lazy workspace paths (H-03 Wave B)."""

from __future__ import annotations

from pathlib import Path

import pytest


def test_workspace_root_follows_reloaded_project_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = tmp_path / "repo_a"
    second = tmp_path / "repo_b"
    first.mkdir()
    second.mkdir()
    monkeypatch.setenv("PROJECT_ROOT", str(first))
    from local_rag.config import reload_runtime_config
    from local_rag.workspace.loader import workspace_root

    reload_runtime_config()
    assert workspace_root() == first / "projects" / "_workspace"

    monkeypatch.setenv("PROJECT_ROOT", str(second))
    reload_runtime_config()
    assert workspace_root() == second / "projects" / "_workspace"
