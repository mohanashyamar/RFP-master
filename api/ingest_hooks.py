"""Post-ingest success hooks for queue workers (serializable hook ids)."""

from __future__ import annotations

from typing import Callable

HOOK_PROJECT = "project"
HOOK_PRODUCT = "product"


def resolve_ingest_success_hook(hook_id: str | None, *, project_id: str | None = None) -> Callable[[], None] | None:
    if not hook_id:
        return None
    if hook_id == HOOK_PRODUCT:
        from api.routes.ingest import on_product_ingest_success

        return on_product_ingest_success
    if hook_id == HOOK_PROJECT and project_id:
        from api.routes.project_ingest import on_project_ingest_success

        return on_project_ingest_success(project_id)
    return None
