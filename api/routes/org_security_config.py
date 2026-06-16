"""Organization-scoped security policy routes."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.deps.admin import require_platform_admin
from api.deps.org_request import require_org_path_admin, require_org_path_reader
from api.openapi_responses import RESPONSE_ORG_POSTGRES
from api.services import org_security_config_service as security_svc

router = APIRouter(prefix="/api/organizations", tags=["organizations", "security"])
admin_router = APIRouter(prefix="/api/admin/organizations", tags=["admin", "security"])


class OrgSecurityPatchRequest(BaseModel):
    password_min_length: int | None = Field(default=None, ge=8, le=128)
    password_require_numbers: bool | None = None
    password_require_uppercase: bool | None = None
    password_require_special: bool | None = None
    password_max_age_days: int | None = Field(default=None, ge=1, le=3650)
    clear_password_max_age_days: bool = False
    mfa_required: bool | None = None
    session_timeout_minutes: int | None = Field(default=None, ge=5, le=525600)
    reset_to_platform_defaults: bool = False


def _require_postgres() -> None:
    from local_rag.db.postgres import is_postgres_store_enabled

    if not is_postgres_store_enabled():
        raise HTTPException(
            status_code=501,
            detail="PROJECT_STORE=postgres is required for org security configuration.",
        )


@router.get("/{org_id}/security", responses=RESPONSE_ORG_POSTGRES)
async def get_org_security(
    org_id: Annotated[str, Depends(require_org_path_reader)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(security_svc.get_org_security, org_id)


@router.patch("/{org_id}/security", responses=RESPONSE_ORG_POSTGRES)
async def patch_org_security(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    body: OrgSecurityPatchRequest,
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(
        security_svc.patch_org_security,
        org_id,
        password_min_length=body.password_min_length,
        password_require_numbers=body.password_require_numbers,
        password_require_uppercase=body.password_require_uppercase,
        password_require_special=body.password_require_special,
        password_max_age_days=body.password_max_age_days,
        clear_password_max_age_days=body.clear_password_max_age_days,
        mfa_required=body.mfa_required,
        session_timeout_minutes=body.session_timeout_minutes,
        reset_to_platform_defaults=body.reset_to_platform_defaults,
    )


@admin_router.get("/{org_id}/security", responses=RESPONSE_ORG_POSTGRES)
async def admin_get_org_security(
    org_id: str,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(security_svc.get_org_security, org_id)


@admin_router.patch("/{org_id}/security", responses=RESPONSE_ORG_POSTGRES)
async def admin_patch_org_security(
    org_id: str,
    body: OrgSecurityPatchRequest,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(
        security_svc.patch_org_security,
        org_id,
        password_min_length=body.password_min_length,
        password_require_numbers=body.password_require_numbers,
        password_require_uppercase=body.password_require_uppercase,
        password_require_special=body.password_require_special,
        password_max_age_days=body.password_max_age_days,
        clear_password_max_age_days=body.clear_password_max_age_days,
        mfa_required=body.mfa_required,
        session_timeout_minutes=body.session_timeout_minutes,
        reset_to_platform_defaults=body.reset_to_platform_defaults,
    )
