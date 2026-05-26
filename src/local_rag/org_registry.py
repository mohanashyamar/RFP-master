"""Organization-level warm runtime over ProjectRegistry."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any

from local_rag import vectorstore
from local_rag.org.context import get_active_org_id, set_active_org_id
from local_rag.project.loader import load_manifest
from local_rag.org.runtime import OrgWarmState, build_org_snapshot, manifest_with_org_index, org_uses_unified_store
from local_rag.project_scope import project_runtime_scope
from local_rag.project_registry import get_project_registry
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

    def to_dict(self) -> dict[str, Any]:
        return {
            "org_id": self.org_id,
            "running": self.running,
            "warmed_count": self.warmed_count,
            "total_collections": self.total_collections,
            "project_ids_running": list(self.project_ids_running),
            "cache_warning": self.cache_warning,
        }


class OrgRegistry:
    """Tracks which organizations are started (all collections warmed)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._running_orgs: set[str] = set()
        self._org_warm: dict[str, OrgWarmState] = {}

    def start_org(self, org_id: str) -> OrgRuntimeStatus:
        registry = get_project_registry()
        project_ids = project_ids_for_org(org_id)
        if not project_ids:
            raise KeyError(f"No collections for organization: {org_id}")
        from local_rag.logger import log
        from local_rag.org.vector_storage import warn_mixed_org_storage

        for message in warn_mixed_org_storage(org_id):
            log.warning("[OrgRegistry.start_org] %s", message)
        unified = org_uses_unified_store(org_id, project_ids)
        with self._lock:
            if unified:
                snapshot, ref_manifest = build_org_snapshot(org_id, project_ids)
                with project_runtime_scope(ref_manifest, snapshot):
                    vectorstore.load()
                warm = OrgWarmState(
                    org_id=org_id,
                    snapshot=snapshot,
                    reference_project_id=project_ids[0],
                    project_ids=tuple(project_ids),
                )
                self._org_warm[org_id] = warm
                for pid in project_ids:
                    manifest = load_manifest(pid)
                    if manifest is None:
                        continue
                    scoped = manifest_with_org_index(manifest, org_id)
                    registry.start(
                        pid,
                        preload_vectorstore=False,
                        snapshot=snapshot,
                        manifest=scoped,
                    )
            else:
                for pid in project_ids:
                    registry.start(pid)
            self._running_orgs.add(org_id)
            set_active_org_id(org_id)
        return self.org_runtime_status(org_id)

    def stop_org(self, org_id: str) -> OrgRuntimeStatus:
        registry = get_project_registry()
        project_ids = project_ids_for_org(org_id)
        with self._lock:
            for pid in project_ids:
                if registry.is_running(pid):
                    registry.stop(pid)
            self._org_warm.pop(org_id, None)
            self._running_orgs.discard(org_id)
            if get_active_org_id() == org_id:
                set_active_org_id(None)
        return self.org_runtime_status(org_id)

    def is_org_running(self, org_id: str) -> bool:
        with self._lock:
            return org_id in self._running_orgs

    def running_org_ids(self) -> list[str]:
        with self._lock:
            return sorted(self._running_orgs)

    def org_runtime_status(self, org_id: str) -> OrgRuntimeStatus:
        registry = get_project_registry()
        project_ids = project_ids_for_org(org_id)
        running = [pid for pid in project_ids if registry.is_running(pid)]
        with self._lock:
            marked = org_id in self._running_orgs
            unified = org_id in self._org_warm
        cache_warning = len(project_ids) > MANAGER_CACHE_MAX and not unified
        is_running = marked and (unified or len(running) > 0)
        warmed = len(project_ids) if unified and marked else len(running)
        return OrgRuntimeStatus(
            org_id=org_id,
            running=is_running,
            warmed_count=warmed,
            total_collections=len(project_ids),
            project_ids_running=running if not unified else list(project_ids),
            cache_warning=cache_warning,
        )

    def activate_org(self, org_id: str, *, stop_previous: bool = False) -> str:
        ws = load_workspace()
        if ws.organization_by_id(org_id) is None:
            raise KeyError(f"Organization not found: {org_id}")
        previous = get_active_org_id()
        if stop_previous and previous and previous != org_id:
            self.stop_org(previous)
        set_active_org_id(org_id)
        return org_id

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
