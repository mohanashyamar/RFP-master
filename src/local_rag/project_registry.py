"""In-process registry of warmed (preloaded) KB projects."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any

from local_rag import vectorstore
from local_rag.core.context import RAGContext
from local_rag.logger import log
from local_rag.project.loader import load_manifest
from local_rag.project.manifest import ProjectManifest
from local_rag.project_scope import project_runtime_scope
from local_rag.runtime_config.snapshot import RuntimeSnapshot
from local_rag.vectorstore.cache import (
    MANAGER_CACHE_MAX,
    evict_snapshot_key,
    manager_cache_key_count,
    snapshot_cache_key_from_snapshot,
)

_CACHE_WARNING_THRESHOLD = MANAGER_CACHE_MAX


@dataclass(frozen=True)
class RunningProject:
    """Preloaded project handles for warm queries."""

    project_id: str
    manifest: ProjectManifest
    snapshot: RuntimeSnapshot
    rag_ctx: RAGContext
    vs_ready: bool


class ProjectRegistry:
    """Tracks warmed projects; does not own isolated RetrievalEngine instances."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._running: dict[str, RunningProject] = {}

    def start(
        self,
        project_id: str,
        *,
        preload_vectorstore: bool = True,
        snapshot: RuntimeSnapshot | None = None,
        manifest: ProjectManifest | None = None,
    ) -> bool:
        """Preload vectorstore for project_id. Returns False if already running."""
        with self._lock:
            if project_id in self._running:
                return False
        manifest = manifest or load_manifest(project_id)
        if manifest is None:
            log.error("[project] Registry start failed — missing manifest project=%s", project_id)
            raise KeyError(f"Project not found: {project_id}")
        snapshot = snapshot if snapshot is not None else RuntimeSnapshot.from_manifest(manifest)
        manifest_dict = manifest.to_dict() if hasattr(manifest, "to_dict") else manifest
        with project_runtime_scope(manifest, snapshot):
            if preload_vectorstore:
                vectorstore.load()
            ready = vectorstore.is_ready() if preload_vectorstore else True
        entry = RunningProject(
            project_id=project_id,
            manifest=manifest,
            snapshot=snapshot,
            rag_ctx=RAGContext.for_snapshot(snapshot, manifest_dict),
            vs_ready=ready,
        )
        with self._lock:
            if project_id in self._running:
                return False
            self._running[project_id] = entry
        return True

    def stop(self, project_id: str) -> bool:
        """Unload warmed project from registry and evict vectorstore cache entry."""
        with self._lock:
            entry = self._running.pop(project_id, None)
        if entry is None:
            return False
        evict_snapshot_key(entry.snapshot)
        return True

    def is_running(self, project_id: str) -> bool:
        with self._lock:
            return project_id in self._running

    def get_running(self, project_id: str) -> RunningProject:
        with self._lock:
            entry = self._running.get(project_id)
        if entry is None:
            raise KeyError(f"Project not running: {project_id}")
        return entry

    def list_running(self) -> list[str]:
        with self._lock:
            return sorted(self._running.keys())

    def runtime_status(self, project_id: str) -> dict[str, Any]:
        with self._lock:
            entry = self._running.get(project_id)
        if entry is None:
            return {
                "running": False,
                "chunk_count": 0,
                "embedding_model": "",
                "db_path": "",
                "cache_warning": False,
            }
        snap = entry.snapshot
        chunk_count = 0
        if entry.vs_ready:
            with project_runtime_scope(entry.manifest, snap):
                if vectorstore.is_ready():
                    chunk_count = vectorstore.status().chunk_count
        cache_key = snapshot_cache_key_from_snapshot(snap)
        return {
            "running": True,
            "chunk_count": chunk_count,
            "embedding_model": snap.get("EMBEDDING_MODEL", ""),
            "db_path": snap.get("VECTOR_DB_PATH", ""),
            "collection_name": snap.active_collection_name(),
            "cache_key": cache_key,
            "cache_warning": manager_cache_key_count() >= _CACHE_WARNING_THRESHOLD,
        }

    def shutdown_all(self) -> None:
        with self._lock:
            entries = list(self._running.values())
            self._running.clear()
        for entry in entries:
            evict_snapshot_key(entry.snapshot)


_default_registry: ProjectRegistry | None = None
_registry_lock = threading.Lock()


def get_project_registry() -> ProjectRegistry:
    global _default_registry
    with _registry_lock:
        if _default_registry is None:
            _default_registry = ProjectRegistry()
        return _default_registry
