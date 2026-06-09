"""Active project pointer must drive MCP/API runtime paths."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from local_rag.project.bootstrap import apply_active_project_to_runtime
from local_rag.project.manifest import new_project_manifest
from local_rag.runtime.bootstrap import load_project_dotenv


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
    monkeypatch.setattr(
        "local_rag.org.storage.resolve_vector_index_for_project",
        lambda _pid, manifest_index=None: dict(manifest_index or {}),
    )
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


def test_apply_active_project_loads_sidecar_env(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    projects = tmp_path / "projects"
    projects.mkdir()
    pid = "sidecar-kb"
    proj_dir = projects / pid
    proj_dir.mkdir()
    (projects / ".active_project").write_text(pid, encoding="utf-8")
    manifest = new_project_manifest(pid, display_name="Sidecar")
    manifest.index["path"] = f"projects/{pid}/vector_db"
    manifest.index["collection"] = "sidecar_kb"
    from local_rag.project.loader import save_manifest

    monkeypatch.setattr(
        "local_rag.project.context._active_file",
        lambda: projects / ".active_project",
    )
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr(
        "local_rag.org.storage.resolve_vector_index_for_project",
        lambda _pid, manifest_index=None: dict(manifest_index or {}),
    )
    save_manifest(manifest)
    (proj_dir / ".env").write_text("SMARTD_TEST_SIDECAR_KEY=from-project-env\n", encoding="utf-8")
    monkeypatch.delenv("SMARTD_TEST_SIDECAR_KEY", raising=False)
    with monkeypatch.context() as m:
        from local_rag import config
        from local_rag.runtime_config.state import set_active_manifest

        set_active_manifest(None)
        config.reload_runtime_config()
        applied = apply_active_project_to_runtime()
    assert applied == pid
    assert os.getenv("SMARTD_TEST_SIDECAR_KEY") == "from-project-env"


def test_project_sidecar_env_does_not_override_existing(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    projects = tmp_path / "projects"
    projects.mkdir()
    pid = "sidecar-priority"
    proj_dir = projects / pid
    proj_dir.mkdir()
    (projects / ".active_project").write_text(pid, encoding="utf-8")
    manifest = new_project_manifest(pid, display_name="Priority")
    manifest.index["path"] = f"projects/{pid}/vector_db"
    manifest.index["collection"] = "priority_kb"
    from local_rag.project.loader import save_manifest

    monkeypatch.setattr(
        "local_rag.project.context._active_file",
        lambda: projects / ".active_project",
    )
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr(
        "local_rag.org.storage.resolve_vector_index_for_project",
        lambda _pid, manifest_index=None: dict(manifest_index or {}),
    )
    save_manifest(manifest)
    (proj_dir / ".env").write_text("SMARTD_TEST_SIDECAR_KEY=from-project-env\n", encoding="utf-8")
    monkeypatch.setenv("SMARTD_TEST_SIDECAR_KEY", "from-host-env")
    with monkeypatch.context() as m:
        from local_rag import config
        from local_rag.runtime_config.state import set_active_manifest

        set_active_manifest(None)
        config.reload_runtime_config()
        apply_active_project_to_runtime()
    assert os.getenv("SMARTD_TEST_SIDECAR_KEY") == "from-host-env"


def test_load_project_dotenv_direct(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    projects = tmp_path / "projects"
    pid = "direct-sidecar"
    proj_dir = projects / pid
    proj_dir.mkdir(parents=True)
    (proj_dir / ".env").write_text("SMARTD_TEST_DIRECT_SIDECAR=direct\n", encoding="utf-8")
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.delenv("SMARTD_TEST_DIRECT_SIDECAR", raising=False)
    loaded = load_project_dotenv(pid)
    assert loaded is not None
    assert os.getenv("SMARTD_TEST_DIRECT_SIDECAR") == "direct"
