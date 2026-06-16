"""Organization-scoped audit log retention routes."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.deps.admin import require_platform_admin
from api.deps.org_request import require_org_path_reader, require_org_path_settings_admin
from api.openapi_responses import RESPONSE_ORG_POSTGRES
from api.services import org_audit_retention_service as audit_svc

router = APIRouter(prefix="/api/organizations", tags=["organizations", "audit-retention"])
admin_router = APIRouter(prefix="/api/admin", tags=["admin", "audit-retention"])


class OrgAuditRetentionPatchRequest(BaseModel):
    audit_retention_days: int | None = Field(default=None, ge=1, le=3650)


def _require_postgres() -> None:
    from local_rag.db.postgres import is_postgres_store_enabled

    if not is_postgres_store_enabled():
        raise HTTPException(
            status_code=501,
            detail="PROJECT_STORE=postgres is required for audit retention configuration.",
        )


def _handle_value_error(exc: ValueError) -> None:
    raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{org_id}/audit-retention", responses=RESPONSE_ORG_POSTGRES)
async def get_org_audit_retention(
    org_id: Annotated[str, Depends(require_org_path_reader)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(audit_svc.get_audit_retention, org_id)


@router.patch("/{org_id}/audit-retention", responses=RESPONSE_ORG_POSTGRES)
async def patch_org_audit_retention(
    org_id: Annotated[str, Depends(require_org_path_settings_admin)],
    body: OrgAuditRetentionPatchRequest,
) -> dict[str, Any]:
    _require_postgres()
    try:
        return await asyncio.to_thread(
            audit_svc.patch_audit_retention,
            org_id,
            audit_retention_days=body.audit_retention_days,
        )
    except ValueError as exc:
        _handle_value_error(exc)


@router.post("/{org_id}/audit-retention/purge", responses=RESPONSE_ORG_POSTGRES)
async def purge_org_audit_retention(
    org_id: Annotated[str, Depends(require_org_path_settings_admin)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(audit_svc.purge_audit_retention, org_id)


@admin_router.post("/audit-retention/purge-all", responses=RESPONSE_ORG_POSTGRES)
async def purge_all_audit_retention(
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(audit_svc.purge_all_audit_retention)
