"""API re-exports for ingest/structure coordination."""

from __future__ import annotations

from local_rag.ingest.running_registry import (
    assert_structure_change_allowed_for_node,
    assert_structure_change_allowed_for_project,
    is_ingest_running,
)

__all__ = [
    "assert_structure_change_allowed_for_node",
    "assert_structure_change_allowed_for_project",
    "is_ingest_running",
]


def is_org_ingest_running(org_id: str) -> bool:
    from local_rag.workspace.org import project_ids_for_org

    return any(is_ingest_running(pid) for pid in project_ids_for_org(org_id))
