"""Organization-scoped model catalog routes (cloud inference credentials)."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from api.deps.org_request import require_org_path_admin, require_org_path_reader
from api.errors import ErrorCode, problem_detail
from api.routes.model_catalog import _catalog_error, _require_catalog_db
from api.services import model_catalog_service as catalog_svc
from local_rag.db.model_catalog_types import ModelCatalogError
from api.openapi_responses import (
    merge_responses,
    RESPONSE_400,
    RESPONSE_401,
    RESPONSE_403,
    RESPONSE_404,
    RESPONSE_409,
    RESPONSE_410,
    RESPONSE_413,
    RESPONSE_415,
    RESPONSE_422,
    RESPONSE_500,
    RESPONSE_501,
    RESPONSE_502,
    RESPONSE_503,
)


router = APIRouter(prefix="/api/organizations", tags=["organizations", "model-catalog"])


class OrgModelConnectRequest(BaseModel):
    platform_model_id: str = Field(..., min_length=1)
    api_key: str = Field(..., min_length=1)


class OrgModelCredentialsRequest(BaseModel):
    api_key: str = Field(..., min_length=1)


@router.get("/{org_id}/models/cloud")
async def list_org_cloud_models(
    org_id: Annotated[str, Depends(require_org_path_reader)],
) -> dict[str, Any]:
    _require_catalog_db()
    connectable = await asyncio.to_thread(catalog_svc.list_org_connectable_models, org_id)
    connected = await asyncio.to_thread(catalog_svc.list_org_connected_models, org_id)
    return {"connectable": connectable, "connected": connected}


@router.post("/{org_id}/models/connect", status_code=status.HTTP_201_CREATED)
async def connect_org_cloud_model(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    body: OrgModelConnectRequest,
) -> dict[str, Any]:
    _require_catalog_db()
    try:
        payload = await asyncio.to_thread(
            catalog_svc.connect_org_model,
            org_id,
            platform_model_id=body.platform_model_id.strip(),
            api_key=body.api_key,
        )
    except Exception as exc:
        _catalog_error(exc)
        return {}
    return payload


@router.patch("/{org_id}/models/{org_model_id}/credentials")
async def update_org_model_credentials(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    org_model_id: str,
    body: OrgModelCredentialsRequest,
) -> dict[str, Any]:
    _require_catalog_db()
    try:
        payload = await asyncio.to_thread(
            catalog_svc.update_org_model_credentials,
            org_id,
            org_model_id,
            api_key=body.api_key,
        )
    except Exception as exc:
        _catalog_error(exc)
        return {}
    return payload


@router.delete("/{org_id}/models/{org_model_id}", responses=RESPONSE_404)
async def disconnect_org_cloud_model(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    org_model_id: str,
) -> dict[str, Any]:
    _require_catalog_db()
    removed = await asyncio.to_thread(catalog_svc.disconnect_org_model, org_id, org_model_id)
    if not removed:
        raise HTTPException(
            status_code=404,
            detail=problem_detail(code=ErrorCode.NOT_FOUND, detail="Organization model not found."),
        )
    return {"deleted": True, "id": org_model_id}
