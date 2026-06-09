"""Admin organization lifecycle (soft-delete)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException

from api.deps.admin import require_platform_admin
from api.errors import raise_from_exception
from api.openapi_responses import RESPONSE_404, RESPONSE_501, merge_responses

router = APIRouter(prefix="/api/admin/organizations", tags=["admin"])


def _require_postgres_store() -> None:
    import os

    if os.getenv("PROJECT_STORE", "").strip().lower() != "postgres":
        raise HTTPException(
            status_code=501,
            detail="PROJECT_STORE=postgres is required for organization admin operations.",
        )


@router.delete("/{org_id}", responses=merge_responses(RESPONSE_501, RESPONSE_404))
def soft_delete_organization_admin(
    org_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    """
    Soft-delete an organization: mark inactive, revoke org-scoped API keys,
    and purge vector data in a background thread.
    """
    _require_postgres_store()
    from api.services.org_deletion import admin_soft_delete_organization

    try:
        return admin_soft_delete_organization(org_id)
    except ValueError as exc:
        raise_from_exception(exc, status_code=404)
