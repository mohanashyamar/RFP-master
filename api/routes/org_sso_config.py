"""Organization-scoped SSO configuration routes."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.deps.org_request import require_org_path_admin, require_org_path_reader
from api.openapi_responses import RESPONSE_ORG_POSTGRES
from api.services import org_sso_config_service as sso_svc
from local_rag.security.request_principal import get_request_principal

router = APIRouter(prefix="/api/organizations", tags=["organizations", "sso"])


class OrgSsoPutRequest(BaseModel):
    provider: str | None = Field(default=None, max_length=16)
    provider_preset: str | None = Field(default=None, max_length=64)
    discovery_url: str | None = Field(default=None, max_length=2048)
    client_id: str | None = Field(default=None, max_length=512)
    client_secret: str | None = Field(default=None, max_length=512)
    clear_client_secret: bool = False
    saml_metadata_url: str | None = Field(default=None, max_length=2048)
    saml_entity_id: str | None = Field(default=None, max_length=512)
    enabled: bool | None = None
    force_sso: bool | None = None
    jit_enabled: bool | None = None
    jit_allowed_domains: list[str] | None = None
    jit_default_role: str | None = Field(default=None, max_length=32)


def _require_postgres() -> None:
    from local_rag.db.postgres import is_postgres_store_enabled

    if not is_postgres_store_enabled():
        raise HTTPException(
            status_code=501,
            detail="PROJECT_STORE=postgres is required for org SSO configuration.",
        )


def _handle_value_error(exc: ValueError) -> None:
    raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{org_id}/sso", responses=RESPONSE_ORG_POSTGRES)
async def get_org_sso(
    org_id: Annotated[str, Depends(require_org_path_reader)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(sso_svc.get_org_sso, org_id)


@router.put("/{org_id}/sso", responses=RESPONSE_ORG_POSTGRES)
async def put_org_sso(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    body: OrgSsoPutRequest,
) -> dict[str, Any]:
    _require_postgres()
    try:
        return await asyncio.to_thread(
            sso_svc.put_org_sso,
            org_id,
            provider=body.provider,
            provider_preset=body.provider_preset,
            discovery_url=body.discovery_url,
            client_id=body.client_id,
            client_secret=body.client_secret,
            clear_client_secret=body.clear_client_secret,
            saml_metadata_url=body.saml_metadata_url,
            saml_entity_id=body.saml_entity_id,
            enabled=body.enabled,
            force_sso=body.force_sso,
            jit_enabled=body.jit_enabled,
            jit_allowed_domains=body.jit_allowed_domains,
            jit_default_role=body.jit_default_role,
        )
    except ValueError as exc:
        _handle_value_error(exc)


@router.delete("/{org_id}/sso", responses=RESPONSE_ORG_POSTGRES)
async def delete_org_sso(
    org_id: Annotated[str, Depends(require_org_path_admin)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(sso_svc.delete_org_sso, org_id)


@router.post("/{org_id}/sso/test", responses=RESPONSE_ORG_POSTGRES)
async def test_org_sso(
    org_id: Annotated[str, Depends(require_org_path_admin)],
) -> dict[str, Any]:
    _require_postgres()
    principal = get_request_principal()
    actor = getattr(principal, "user_id", None) if principal else None
    try:
        return await asyncio.to_thread(sso_svc.test_org_sso, org_id, actor_user_id=actor)
    except ValueError as exc:
        _handle_value_error(exc)


@router.post("/{org_id}/sso/refresh-metadata", responses=RESPONSE_ORG_POSTGRES)
async def refresh_org_sso_metadata(
    org_id: Annotated[str, Depends(require_org_path_admin)],
) -> dict[str, Any]:
    _require_postgres()
    try:
        return await asyncio.to_thread(sso_svc.refresh_org_saml_metadata, org_id)
    except ValueError as exc:
        _handle_value_error(exc)
