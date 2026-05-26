"""Track in-flight ingest jobs by collection ``project_id`` (kernel-visible)."""

from __future__ import annotations

import threading

_running: set[str] = set()
_lock = threading.Lock()


def mark_ingest_started(project_id: str) -> None:
    if not project_id:
        return
    from local_rag.ingest.errors import IngestBusy

    with _lock:
        if project_id in _running:
            raise IngestBusy(
                f"Ingest is already running for collection {project_id!r}. "
                "Wait for the current ingest to finish.",
            )
        _running.add(project_id)


def mark_ingest_finished(project_id: str) -> None:
    if not project_id:
        return
    with _lock:
        _running.discard(project_id)


def is_ingest_running(project_id: str) -> bool:
    if not project_id:
        return False
    with _lock:
        return project_id in _running


def assert_structure_change_allowed_for_project(project_id: str) -> None:
    if is_ingest_running(project_id):
        raise ValueError(
            f"Ingest is running for collection {project_id!r}. "
            "Wait for ingest to finish before moving or reorganizing this collection.",
        )


def assert_structure_change_allowed_for_node(node_id: str) -> None:
    from local_rag.workspace.loader import load_workspace
    from local_rag.workspace.operations import collection_project_ids_for_scope

    manifest = load_workspace()
    node = manifest.node_by_id(node_id)
    if node is None:
        return
    if manifest.is_library_node(node) and node.project_id:
        assert_structure_change_allowed_for_project(node.project_id)
        return
    for pid in collection_project_ids_for_scope(node_id):
        assert_structure_change_allowed_for_project(pid)
