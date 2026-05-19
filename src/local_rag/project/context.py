"""Active KB project context for bench API and ingest."""

from __future__ import annotations

from pathlib import Path

from local_rag import config
from local_rag.project.manifest import validate_project_id

_ACTIVE_FILE = config.PROJECT_ROOT / "projects" / ".active_project"


def get_active_project_id() -> str | None:
    if not _ACTIVE_FILE.is_file():
        return None
    raw = _ACTIVE_FILE.read_text(encoding="utf-8").strip()
    if not raw:
        return None
    try:
        validate_project_id(raw)
    except ValueError:
        return None
    return raw


def set_active_project_id(project_id: str | None) -> None:
    _ACTIVE_FILE.parent.mkdir(parents=True, exist_ok=True)
    if project_id is None:
        if _ACTIVE_FILE.exists():
            _ACTIVE_FILE.unlink()
        return
    validate_project_id(project_id)
    _ACTIVE_FILE.write_text(project_id, encoding="utf-8")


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
    return config.PROJECT_ROOT / "vector_db" / "uploads"
