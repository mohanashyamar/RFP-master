"""Post-ingest success hooks for queue workers (serializable hook ids)."""

from __future__ import annotations

from typing import Callable

HOOK_PROJECT = "project"


def resolve_ingest_success_hook(
    hook_id: str | None,
    *,
    project_id: str | None = None,
    org_id: str | None = None,
) -> Callable[[], None] | None:
    if hook_id == HOOK_PROJECT and project_id:
        from api.routes.project_ingest import on_project_ingest_success

        return on_project_ingest_success(project_id, org_id=org_id)
    return None
