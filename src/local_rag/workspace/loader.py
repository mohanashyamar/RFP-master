"""Load and save workspace.yaml."""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path

from local_rag.compatibility.types import CompatibilityIssue
from local_rag.project.io import dumps_manifest, loads_manifest
from local_rag.workspace.migrate import DEFAULT_STRUCTURE_SCHEMA, adopt_legacy_projects
from local_rag.workspace.schema import (
    WORKSPACE_DIR_NAME,
    WORKSPACE_FILENAME,
    WorkspaceManifest,
)
from local_rag.workspace.validator import validate_workspace

def workspace_root() -> Path:
    """Workspace directory. Avoid rebuilding RAGConfig while config is being loaded."""
    from local_rag.core.config_builder import peek_active_rag_config

    cfg = peek_active_rag_config()
    if cfg is not None:
        root = cfg.storage.project_root
    else:
        import os

        from local_rag.runtime_config.resolver import project_root

        raw = os.environ.get("PROJECT_ROOT", "").strip()
        if raw:
            root = Path(raw).expanduser().resolve()
        else:
            from local_rag import config as core_config

            root = Path(getattr(core_config, "PROJECT_ROOT", project_root()))
    return Path(root) / "projects" / WORKSPACE_DIR_NAME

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
    import os

    if os.getenv("PROJECT_STORE", "").strip().lower() == "postgres":
        from local_rag.workspace.store import resolve_workspace_store

        return resolve_workspace_store().load(create_if_missing=create_if_missing)
    return _load_workspace_yaml(create_if_missing=create_if_missing)


def _load_workspace_yaml(*, create_if_missing: bool = True) -> WorkspaceManifest:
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


def _blocking_persist_issues(issues: list[CompatibilityIssue]) -> list[CompatibilityIssue]:
    """Blocking issues that prevent persisting workspace.yaml (unplaced nodes are allowed)."""
    return [
        i for i in issues
        if i.severity == "block" and i.code != "WORKSPACE_UNPLACED_NODE"
    ]


def save_workspace(manifest: WorkspaceManifest) -> Path:
    """Persist workspace manifest and refresh the in-process cache.

    All workspace mutations (org CRUD, node operations) must go through this function
    or ``clear_workspace_cache()`` after external edits to workspace.yaml.
    """
    global _workspace_cache, _workspace_cache_fingerprint
    import os

    if os.getenv("PROJECT_STORE", "").strip().lower() == "postgres":
        from local_rag.workspace.store import resolve_workspace_store

        issues = validate_workspace(manifest)
        blocking = _blocking_persist_issues(issues)
        if blocking:
            raise ValueError(blocking[0].message)
        store = resolve_workspace_store()
        try:
            store.save(manifest)
        except Exception as exc:
            from local_rag.db.errors import ConcurrentUpdateError

            if isinstance(exc, ConcurrentUpdateError):
                raise ValueError(str(exc)) from exc
            raise
        with _workspace_cache_lock:
            _workspace_cache = manifest
            _workspace_cache_fingerprint = ""
        return workspace_path()
    issues = validate_workspace(manifest)
    blocking = _blocking_persist_issues(issues)
    if blocking:
        raise ValueError(blocking[0].message)
    path = workspace_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps_manifest(manifest.to_dict()), encoding="utf-8")
    with _workspace_cache_lock:
        _workspace_cache = manifest
        _workspace_cache_fingerprint = _workspace_file_fingerprint(path)
    return path


def validate_workspace_issues(manifest: WorkspaceManifest | None = None) -> list[CompatibilityIssue]:
    ws = manifest or load_workspace(create_if_missing=False)
    return validate_workspace(ws)
