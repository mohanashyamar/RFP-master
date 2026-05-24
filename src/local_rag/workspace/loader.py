"""Load and save workspace.yaml."""

from __future__ import annotations

import threading
from pathlib import Path

from local_rag import config
from local_rag.compatibility.types import CompatibilityIssue
from local_rag.project.io import dumps_manifest, loads_manifest
from local_rag.workspace.migrate import DEFAULT_STRUCTURE_SCHEMA, adopt_legacy_projects
from local_rag.workspace.schema import (
    WORKSPACE_DIR_NAME,
    WORKSPACE_FILENAME,
    WorkspaceManifest,
)
from local_rag.workspace.validator import validate_workspace

WORKSPACE_ROOT = config.PROJECT_ROOT / "projects" / WORKSPACE_DIR_NAME

_workspace_cache: WorkspaceManifest | None = None
_workspace_cache_mtime: float = 0.0
_workspace_cache_lock = threading.RLock()


def clear_workspace_cache() -> None:
    """Invalidate in-process workspace cache (e.g. after external file edit)."""
    global _workspace_cache, _workspace_cache_mtime
    with _workspace_cache_lock:
        _workspace_cache = None
        _workspace_cache_mtime = 0.0


def workspace_path() -> Path:
    WORKSPACE_ROOT.mkdir(parents=True, exist_ok=True)
    return WORKSPACE_ROOT / WORKSPACE_FILENAME


def _ensure_structure_schema(manifest: WorkspaceManifest) -> bool:
    """Inject default flexible schema when missing; return True if mutated."""
    if manifest.structure_schema and manifest.structure_schema.get("library_types"):
        return False
    manifest.structure_schema = dict(DEFAULT_STRUCTURE_SCHEMA)
    return True


def load_workspace(*, create_if_missing: bool = True) -> WorkspaceManifest:
    global _workspace_cache, _workspace_cache_mtime
    path = workspace_path()
    if not path.is_file():
        if not create_if_missing:
            raise FileNotFoundError("workspace.yaml not found")
        manifest = adopt_legacy_projects()
        save_workspace(manifest)
        return manifest
    mtime = path.stat().st_mtime
    with _workspace_cache_lock:
        if _workspace_cache is not None and mtime == _workspace_cache_mtime:
            return _workspace_cache
    text = path.read_text(encoding="utf-8")
    import yaml
    data = yaml.safe_load(text.strip()) or {}
    if not isinstance(data, dict):
        raise ValueError("workspace.yaml must be a mapping")
    manifest = WorkspaceManifest.from_dict(data)
    if _ensure_structure_schema(manifest):
        save_workspace(manifest)
        return manifest
    with _workspace_cache_lock:
        _workspace_cache = manifest
        _workspace_cache_mtime = mtime
    return manifest


def save_workspace(manifest: WorkspaceManifest) -> Path:
    issues = validate_workspace(manifest)
    blocking = [i for i in issues if i.severity == "block"]
    if blocking:
        raise ValueError(blocking[0].message)
    path = workspace_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps_manifest(manifest.to_dict()), encoding="utf-8")
    global _workspace_cache, _workspace_cache_mtime
    with _workspace_cache_lock:
        _workspace_cache = manifest
        _workspace_cache_mtime = path.stat().st_mtime
    return path


def validate_workspace_issues(manifest: WorkspaceManifest | None = None) -> list[CompatibilityIssue]:
    ws = manifest or load_workspace(create_if_missing=False)
    return validate_workspace(ws)
