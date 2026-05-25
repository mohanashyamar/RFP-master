"""Active KB project context for bench API and ingest."""

from __future__ import annotations

from pathlib import Path

from local_rag.project.manifest import validate_project_id
from local_rag.project.loader import projects_root
from local_rag.runtime_config.paths import active_project_root

def _active_file() -> Path:
    return projects_root() / ".active_project"


def get_active_project_id() -> str | None:
    active_path = _active_file()
    if not active_path.is_file():
        return None
    raw = active_path.read_text(encoding="utf-8").strip()
    if not raw:
        return None
    try:
        validate_project_id(raw)
    except ValueError:
        return None
    return raw


def set_active_project_id(project_id: str | None) -> None:
    active_path = _active_file()
    active_path.parent.mkdir(parents=True, exist_ok=True)
    if project_id is None:
        if active_path.exists():
            active_path.unlink()
        return
    validate_project_id(project_id)
    active_path.write_text(project_id, encoding="utf-8")


def project_uploads_dir(project_id: str) -> Path:
    from local_rag.project.loader import project_dir
    path = project_dir(project_id) / "uploads"
    path.mkdir(parents=True, exist_ok=True)
    return path


def resolve_uploads_dir() -> Path:
    """Staging directory: project uploads when active, else legacy global."""
    pid = get_active_project_id()
    if pid:
        return project_uploads_dir(pid)
    return active_project_root() / "vector_db" / "uploads"
