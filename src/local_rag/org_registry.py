"""Organization-level warm runtime over ProjectRegistry."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any

from local_rag import vectorstore
from local_rag.org.context import get_active_org_id
from local_rag.project.loader import load_manifest
from local_rag.org.runtime import OrgWarmState, manifest_with_resolved_index, reference_org_snapshot
from local_rag.project_scope import project_runtime_scope
from local_rag.project_registry import get_project_registry
from local_rag.runtime_config.snapshot import RuntimeSnapshot
from local_rag.vectorstore.cache import MANAGER_CACHE_MAX
from local_rag.workspace.org import project_ids_for_org
from local_rag.workspace.loader import load_workspace


@dataclass(frozen=True)
class OrgRuntimeStatus:
    org_id: str
    running: bool
    warmed_count: int
    total_collections: int
    project_ids_running: list[str]
    cache_warning: bool
    warm_mode: str = "stopped"

    def to_dict(self) -> dict[str, Any]:
        return {
            "org_id": self.org_id,
            "running": self.running,
            "warmed_count": self.warmed_count,
            "total_collections": self.total_collections,
            "project_ids_running": list(self.project_ids_running),
            "cache_warning": self.cache_warning,
            "warm_mode": self.warm_mode,
        }


class OrgRegistry:
    """Tracks which organizations are started (all collections warmed)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._running_orgs: set[str] = set()
        self._stopped_orgs: set[str] = set()
        self._org_warm: dict[str, OrgWarmState] = {}
        self._active_org_id: str | None = None
        self._runtime_errors: dict[str, str] = {}

    def start_org(self, org_id: str) -> OrgRuntimeStatus:
        registry = get_project_registry()
        project_ids = project_ids_for_org(org_id)
        if not project_ids:
            raise KeyError(f"No collections for organization: {org_id}")
        from local_rag.logger import log
        from local_rag.org.storage import ensure_org_vector_store
        from local_rag.org.vector_storage import warn_mixed_org_storage

        ensure_org_vector_store(org_id)
        for message in warn_mixed_org_storage(org_id):
            log.warning("[OrgRegistry.start_org] %s", message)
        with self._lock:
            self._stopped_orgs.discard(org_id)
            ref_snapshot, _ref_manifest = reference_org_snapshot(org_id, project_ids)
            for pid in project_ids:
                manifest = load_manifest(pid)
                if manifest is None:
                    continue
                scoped = manifest_with_resolved_index(manifest, org_id)
                snapshot = RuntimeSnapshot.from_manifest(scoped)
                with project_runtime_scope(scoped, snapshot):
                    vectorstore.load()
                registry.start(
                    pid,
                    preload_vectorstore=False,
                    snapshot=snapshot,
                    manifest=scoped,
                )
            warm = OrgWarmState(
                org_id=org_id,
                snapshot=ref_snapshot,
                reference_project_id=project_ids[0],
                project_ids=tuple(project_ids),
            )
            self._org_warm[org_id] = warm
            self._running_orgs.add(org_id)
            self._runtime_errors.pop(org_id, None)
        return self.org_runtime_status(org_id)

    def stop_org(self, org_id: str) -> OrgRuntimeStatus:
        registry = get_project_registry()
        project_ids = project_ids_for_org(org_id)
        with self._lock:
            self._stopped_orgs.add(org_id)
            for pid in project_ids:
                if registry.is_running(pid):
                    registry.stop(pid)
            self._org_warm.pop(org_id, None)
            self._running_orgs.discard(org_id)
            if self._active_org_id == org_id:
                self._active_org_id = None
        return self.org_runtime_status(org_id)

    def is_org_running(self, org_id: str) -> bool:
        with self._lock:
            return org_id in self._running_orgs

    def is_org_stopped(self, org_id: str) -> bool:
        """True after ``stop_org`` until the next ``start_org`` (in-process only)."""
        with self._lock:
            return org_id in self._stopped_orgs

    def get_runtime_error(self, org_id: str) -> str | None:
        with self._lock:
            text = self._runtime_errors.get(org_id)
            return text if text else None

    def set_runtime_error(self, org_id: str, message: str) -> None:
        with self._lock:
            self._runtime_errors[org_id] = str(message).strip()

    def clear_runtime_error(self, org_id: str) -> None:
        with self._lock:
            self._runtime_errors.pop(org_id, None)

    def running_org_ids(self) -> list[str]:
        registry = get_project_registry()
        with self._lock:
            ids = set(self._running_orgs)
        for org in load_workspace().organizations:
            oid = org.id
            if any(registry.is_running(pid) for pid in project_ids_for_org(oid)):
                ids.add(oid)
        return sorted(ids)

    def running_org_ids_for_scope(self, allowed_org_ids: set[str] | None) -> list[str]:
        ids = self.running_org_ids()
        if allowed_org_ids is None:
            return ids
        return [org_id for org_id in ids if org_id in allowed_org_ids]

    def org_runtime_status(self, org_id: str) -> OrgRuntimeStatus:
        registry = get_project_registry()
        project_ids = project_ids_for_org(org_id)
        running = [pid for pid in project_ids if registry.is_running(pid)]
        with self._lock:
            marked = org_id in self._running_orgs
            unified = org_id in self._org_warm
        cache_warning = len(project_ids) > MANAGER_CACHE_MAX
        total = len(project_ids)
        warmed = len(project_ids) if unified and marked else len(running)
        if total == 0 or len(running) == 0:
            warm_mode = "stopped"
        elif marked and unified:
            warm_mode = "full"
        elif warmed >= total and total > 0:
            warm_mode = "full"
        else:
            warm_mode = "partial"
        is_running = len(running) > 0
        return OrgRuntimeStatus(
            org_id=org_id,
            running=is_running,
            warmed_count=warmed,
            total_collections=total,
            project_ids_running=list(project_ids) if unified and marked else running,
            cache_warning=cache_warning,
            warm_mode=warm_mode,
        )

    def activate_org(self, org_id: str, *, stop_previous: bool = False) -> str:
        ws = load_workspace()
        if ws.organization_by_id(org_id) is None:
            raise KeyError(f"Organization not found: {org_id}")
        with self._lock:
            previous = self._active_org_id
            self._active_org_id = org_id
        if not stop_previous or not previous or previous == org_id:
            with self._lock:
                return self._active_org_id or org_id
        with self._lock:
            if self._active_org_id != org_id:
                return self._active_org_id or org_id
        self.stop_org(previous)
        with self._lock:
            return self._active_org_id or org_id

    def active_org_id(self) -> str | None:
        with self._lock:
            return self._active_org_id

    def shutdown_all(self) -> None:
        with self._lock:
            org_ids = list(self._running_orgs)
            self._org_warm.clear()
        for oid in org_ids:
            self.stop_org(oid)
        get_project_registry().shutdown_all()


_org_registry: OrgRegistry | None = None
_org_registry_lock = threading.Lock()


def get_org_registry() -> OrgRegistry:
    global _org_registry
    with _org_registry_lock:
        if _org_registry is None:
            _org_registry = OrgRegistry()
        return _org_registry
