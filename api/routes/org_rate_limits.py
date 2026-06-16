"""Organization-scoped rate limit configuration routes."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.deps.admin import require_platform_admin
from api.deps.org_request import require_org_path_admin, require_org_path_reader
from api.openapi_responses import RESPONSE_ORG_POSTGRES
from api.services import org_rate_limit_service as rate_svc

router = APIRouter(prefix="/api/organizations", tags=["organizations", "rate-limits"])
admin_router = APIRouter(prefix="/api/admin/organizations", tags=["admin", "rate-limits"])


class OrgRateLimitPatchRequest(BaseModel):
    general_per_minute: int | None = Field(default=None, ge=1, le=100_000)
    login_per_minute: int | None = Field(default=None, ge=1, le=10_000)
    ingest_start_per_minute: int | None = Field(default=None, ge=1, le=10_000)
    ingest_org_start_per_minute: int | None = Field(default=None, ge=1, le=10_000)
    tier: str | None = Field(default=None, max_length=32)


def _require_postgres() -> None:
    from local_rag.db.postgres import is_postgres_store_enabled

    if not is_postgres_store_enabled():
        raise HTTPException(
            status_code=501,
            detail="PROJECT_STORE=postgres is required for org rate limit configuration.",
        )


@router.get("/{org_id}/rate-limits", responses=RESPONSE_ORG_POSTGRES)
async def get_org_rate_limits(
    org_id: Annotated[str, Depends(require_org_path_reader)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(rate_svc.get_org_rate_limits, org_id)


@router.patch("/{org_id}/rate-limits", responses=RESPONSE_ORG_POSTGRES)
async def patch_org_rate_limits(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    body: OrgRateLimitPatchRequest,
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(
        rate_svc.patch_org_rate_limits,
        org_id,
        general_per_minute=body.general_per_minute,
        login_per_minute=body.login_per_minute,
        ingest_start_per_minute=body.ingest_start_per_minute,
        ingest_org_start_per_minute=body.ingest_org_start_per_minute,
        tier=body.tier,
    )


@admin_router.get("/{org_id}/rate-limits", responses=RESPONSE_ORG_POSTGRES)
async def admin_get_org_rate_limits(
    org_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(rate_svc.get_org_rate_limits, org_id)


@admin_router.patch("/{org_id}/rate-limits", responses=RESPONSE_ORG_POSTGRES)
async def admin_patch_org_rate_limits(
    org_id: str,
    body: OrgRateLimitPatchRequest,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(
        rate_svc.patch_org_rate_limits,
        org_id,
        general_per_minute=body.general_per_minute,
        login_per_minute=body.login_per_minute,
        ingest_start_per_minute=body.ingest_start_per_minute,
        ingest_org_start_per_minute=body.ingest_org_start_per_minute,
        tier=body.tier,
    )
