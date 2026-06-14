"""Organization-scoped custom RBAC role routes."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.deps.org_request import require_org_path_reader, require_org_path_settings_admin
from api.openapi_responses import RESPONSE_ORG_POSTGRES, RESPONSE_ORG_POSTGRES_ADMIN
from api.services import org_custom_roles_service as roles_svc

router = APIRouter(prefix="/api/organizations", tags=["organizations", "roles"])


class OrgCustomRoleCreateRequest(BaseModel):
    role_key: str = Field(..., min_length=1, max_length=32)
    display_name: str = Field(..., min_length=1, max_length=128)
    permissions: list[str] = Field(default_factory=list)


class OrgCustomRolePatchRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=128)
    permissions: list[str] | None = None


def _require_postgres() -> None:
    from local_rag.db.postgres import is_postgres_store_enabled

    if not is_postgres_store_enabled():
        raise HTTPException(
            status_code=501,
            detail="PROJECT_STORE=postgres is required for org custom roles.",
        )


def _handle_value_error(exc: ValueError) -> None:
    raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{org_id}/roles", responses=RESPONSE_ORG_POSTGRES)
async def list_org_roles(
    org_id: Annotated[str, Depends(require_org_path_reader)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(roles_svc.list_roles, org_id)


@router.post("/{org_id}/roles", status_code=201, responses=RESPONSE_ORG_POSTGRES)
async def create_org_role(
    org_id: Annotated[str, Depends(require_org_path_settings_admin)],
    body: OrgCustomRoleCreateRequest,
) -> dict[str, Any]:
    _require_postgres()
    try:
        return await asyncio.to_thread(
            roles_svc.create_role,
            org_id,
            role_key=body.role_key,
            display_name=body.display_name,
            permissions=body.permissions,
        )
    except ValueError as exc:
        _handle_value_error(exc)


@router.patch("/{org_id}/roles/{role_key}", responses=RESPONSE_ORG_POSTGRES)
async def patch_org_role(
    org_id: Annotated[str, Depends(require_org_path_settings_admin)],
    role_key: str,
    body: OrgCustomRolePatchRequest,
) -> dict[str, Any]:
    _require_postgres()
    try:
        return await asyncio.to_thread(
            roles_svc.update_role,
            org_id,
            role_key,
            display_name=body.display_name,
            permissions=body.permissions,
        )
    except ValueError as exc:
        _handle_value_error(exc)


@router.delete("/{org_id}/roles/{role_key}", responses=RESPONSE_ORG_POSTGRES)
async def delete_org_role(
    org_id: Annotated[str, Depends(require_org_path_settings_admin)],
    role_key: str,
) -> dict[str, Any]:
    _require_postgres()
    try:
        return await asyncio.to_thread(roles_svc.delete_role, org_id, role_key)
    except ValueError as exc:
        _handle_value_error(exc)


@router.get("/{org_id}/access", responses=RESPONSE_ORG_POSTGRES_ADMIN)
async def get_org_access(
    org_id: Annotated[str, Depends(require_org_path_reader)],
) -> dict[str, Any]:
    from api.deps.org_role import resolve_effective_org_role

    _require_postgres()
    role = resolve_effective_org_role(org_id)
    if role is None:
        raise HTTPException(status_code=403, detail="Organization membership required.")
    return await asyncio.to_thread(roles_svc.get_org_access, org_id, role)
