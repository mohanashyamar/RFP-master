"""Load and save workspace.yaml."""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path

from local_rag.compatibility.types import CompatibilityIssue
from local_rag.runtime_config.paths import active_project_root
from local_rag.project.io import dumps_manifest, loads_manifest
from local_rag.workspace.migrate import DEFAULT_STRUCTURE_SCHEMA, adopt_legacy_projects
from local_rag.workspace.schema import (
    WORKSPACE_DIR_NAME,
    WORKSPACE_FILENAME,
    WorkspaceManifest,
)
from local_rag.workspace.validator import validate_workspace

def workspace_root() -> Path:
    return active_project_root() / "projects" / WORKSPACE_DIR_NAME

_workspace_cache: WorkspaceManifest | None = None
_workspace_cache_fingerprint: str = ""
_workspace_cache_lock = threading.RLock()


def _workspace_file_fingerprint(path: Path) -> str:
    """Content hash for cache invalidation (mtime alone can miss restored files)."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def clear_workspace_cache() -> None:
    """Invalidate in-process workspace cache (e.g. after external file edit)."""
    global _workspace_cache, _workspace_cache_fingerprint
    with _workspace_cache_lock:
        _workspace_cache = None
        _workspace_cache_fingerprint = ""


def workspace_path() -> Path:
    root = workspace_root()
    root.mkdir(parents=True, exist_ok=True)
    return root / WORKSPACE_FILENAME


def _ensure_structure_schema(manifest: WorkspaceManifest) -> bool:
    """Inject default flexible schema when missing; return True if mutated."""
    if manifest.structure_schema and manifest.structure_schema.get("library_types"):
        return False
    manifest.structure_schema = dict(DEFAULT_STRUCTURE_SCHEMA)
    return True


def load_workspace(*, create_if_missing: bool = True) -> WorkspaceManifest:
    global _workspace_cache, _workspace_cache_fingerprint
    path = workspace_path()
    if not path.is_file():
        if not create_if_missing:
            raise FileNotFoundError("workspace.yaml not found")
        manifest = adopt_legacy_projects()
        save_workspace(manifest)
        return manifest
    fingerprint = _workspace_file_fingerprint(path)
    with _workspace_cache_lock:
        if _workspace_cache is not None and fingerprint == _workspace_cache_fingerprint:
            return _workspace_cache
    text = path.read_text(encoding="utf-8")
    import yaml
    data = yaml.safe_load(text.strip()) or {}
    if not isinstance(data, dict):
        raise ValueError("workspace.yaml must be a mapping")
    manifest = WorkspaceManifest.from_dict(data)
    if manifest.schema_version < 3 or not manifest.organizations:
        from local_rag.workspace.migrate_v3 import migrate_manifest_to_v3
        manifest = migrate_manifest_to_v3(manifest)
        blocking = [i for i in validate_workspace(manifest) if i.severity == "block"]
        if not blocking:
            save_workspace(manifest)
            return manifest
    if _ensure_structure_schema(manifest):
        blocking = [i for i in validate_workspace(manifest) if i.severity == "block"]
        if not blocking:
            save_workspace(manifest)
            return manifest
    with _workspace_cache_lock:
        _workspace_cache = manifest
        _workspace_cache_fingerprint = fingerprint
    return manifest


def save_workspace(manifest: WorkspaceManifest) -> Path:
    issues = validate_workspace(manifest)
    blocking = [i for i in issues if i.severity == "block"]
    if blocking:
        raise ValueError(blocking[0].message)
    path = workspace_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps_manifest(manifest.to_dict()), encoding="utf-8")
    global _workspace_cache, _workspace_cache_fingerprint
    with _workspace_cache_lock:
        _workspace_cache = manifest
        _workspace_cache_fingerprint = _workspace_file_fingerprint(path)
    return path


def validate_workspace_issues(manifest: WorkspaceManifest | None = None) -> list[CompatibilityIssue]:
    ws = manifest or load_workspace(create_if_missing=False)
    return validate_workspace(ws)
