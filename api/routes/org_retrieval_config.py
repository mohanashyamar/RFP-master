"""Organization-scoped retrieval tuning configuration routes."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.deps.org_request import require_org_path_reader, require_org_path_settings_admin
from api.deps.postgres_store import require_org_postgres_store
from api.openapi_responses import RESPONSE_ORG_POSTGRES
from api.services import org_retrieval_config_service as retrieval_svc

router = APIRouter(
    prefix="/api/organizations",
    tags=["organizations", "retrieval-config"],
    responses=RESPONSE_ORG_POSTGRES,
)


class OrgRetrievalPatchRequest(BaseModel):
    values: dict[str, str] | None = None
    reset_to_platform_defaults: bool = False


def _handle_value_error(exc: ValueError) -> None:
    raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{org_id}/retrieval-config", responses=RESPONSE_ORG_POSTGRES)
async def get_org_retrieval_config(
    org_id: Annotated[str, Depends(require_org_path_reader)],
    _: Annotated[None, Depends(require_org_postgres_store)],
) -> dict[str, Any]:
    return await asyncio.to_thread(retrieval_svc.get_org_retrieval_config, org_id)


@router.patch("/{org_id}/retrieval-config", responses=RESPONSE_ORG_POSTGRES)
async def patch_org_retrieval_config(
    org_id: Annotated[str, Depends(require_org_path_settings_admin)],
    body: OrgRetrievalPatchRequest,
    _: Annotated[None, Depends(require_org_postgres_store)],
) -> dict[str, Any]:
    try:
        return await asyncio.to_thread(
            retrieval_svc.patch_org_retrieval_config,
            org_id,
            values=body.values,
            reset_to_platform_defaults=body.reset_to_platform_defaults,
        )
    except ValueError as exc:
        _handle_value_error(exc)


@router.delete("/{org_id}/retrieval-config", responses=RESPONSE_ORG_POSTGRES)
async def delete_org_retrieval_config(
    org_id: Annotated[str, Depends(require_org_path_settings_admin)],
    _: Annotated[None, Depends(require_org_postgres_store)],
) -> dict[str, Any]:
    return await asyncio.to_thread(retrieval_svc.delete_org_retrieval, org_id)
