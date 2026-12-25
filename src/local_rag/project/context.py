"""Active KB project context for API and ingest."""

from __future__ import annotations

import contextvars
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from local_rag.project.loader import projects_root
from local_rag.project.manifest import validate_project_id
from local_rag.runtime_config.paths import active_project_root

_scoped_project_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "scoped_project_id",
    default=None,
)


def _active_file() -> Path:
    return projects_root() / ".active_project"


def get_scoped_project_id() -> str | None:
    """Return the request/worker-scoped project_id (ContextVar only, never reads disk)."""
    raw = _scoped_project_id.get()
    if raw:
        return raw
    from local_rag.runtime_config.state import get_request_manifest

    manifest = get_request_manifest()
    if manifest is None:
        return None
    pid = getattr(manifest, "project_id", None)
    if pid:
        return str(pid)
    if isinstance(manifest, dict) and manifest.get("project_id"):
        return str(manifest["project_id"])
    return None


def set_scoped_project_id(project_id: str | None) -> contextvars.Token[str | None]:
    """Bind project_id to the current async/thread context without touching .active_project."""
    if project_id is not None:
        validate_project_id(project_id)
    return _scoped_project_id.set(project_id)


def reset_scoped_project_id(token: contextvars.Token[str | None]) -> None:
    _scoped_project_id.reset(token)


@contextmanager
def scoped_project_id(project_id: str | None) -> Iterator[None]:
    """Context manager for isolated per-request/per-worker project scope."""
    token = set_scoped_project_id(project_id)
    try:
        yield
    finally:
        reset_scoped_project_id(token)


def get_active_project_id() -> str | None:
    scoped = get_scoped_project_id()
    if scoped:
        return scoped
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


def resolve_uploads_dir(project_id: str | None = None) -> Path:
    """Staging directory: explicit/scoped project uploads when active, else legacy global."""
    pid = project_id or get_active_project_id()
    if pid:
        return project_uploads_dir(pid)
    return active_project_root() / "vector_db" / "uploads"
