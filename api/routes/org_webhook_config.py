"""Organization-scoped webhook configuration routes."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.deps.org_request import require_org_path_admin, require_org_path_reader
from api.openapi_responses import RESPONSE_ORG_POSTGRES
from api.services import org_webhook_config_service as webhook_svc

router = APIRouter(prefix="/api/organizations", tags=["organizations", "webhooks"])


class OrgWebhookPutRequest(BaseModel):
    webhook_url: str | None = Field(default=None, max_length=2048)
    webhook_secret: str | None = Field(default=None, max_length=512)
    clear_secret: bool = False
    timeout_seconds: int | None = Field(default=None, ge=1, le=300)
    max_attempts: int | None = Field(default=None, ge=1, le=20)
    backoff_seconds: list[int] | None = None
    enabled: bool | None = None


def _require_postgres() -> None:
    from local_rag.db.postgres import is_postgres_store_enabled

    if not is_postgres_store_enabled():
        raise HTTPException(
            status_code=501,
            detail="PROJECT_STORE=postgres is required for org webhook configuration.",
        )


def _handle_value_error(exc: ValueError) -> None:
    raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/{org_id}/webhook", responses=RESPONSE_ORG_POSTGRES)
async def get_org_webhook(
    org_id: Annotated[str, Depends(require_org_path_reader)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(webhook_svc.get_org_webhook, org_id)


@router.put("/{org_id}/webhook", responses=RESPONSE_ORG_POSTGRES)
async def put_org_webhook(
    org_id: Annotated[str, Depends(require_org_path_admin)],
    body: OrgWebhookPutRequest,
) -> dict[str, Any]:
    _require_postgres()
    try:
        return await asyncio.to_thread(
            webhook_svc.put_org_webhook,
            org_id,
            webhook_url=body.webhook_url,
            webhook_secret=body.webhook_secret,
            clear_secret=body.clear_secret,
            timeout_seconds=body.timeout_seconds,
            max_attempts=body.max_attempts,
            backoff_seconds=body.backoff_seconds,
            enabled=body.enabled,
        )
    except ValueError as exc:
        _handle_value_error(exc)


@router.delete("/{org_id}/webhook", responses=RESPONSE_ORG_POSTGRES)
async def delete_org_webhook(
    org_id: Annotated[str, Depends(require_org_path_admin)],
) -> dict[str, Any]:
    _require_postgres()
    return await asyncio.to_thread(webhook_svc.delete_org_webhook, org_id)


@router.post("/{org_id}/webhook/test", responses=RESPONSE_ORG_POSTGRES)
async def test_org_webhook(
    org_id: Annotated[str, Depends(require_org_path_admin)],
) -> dict[str, Any]:
    _require_postgres()
    try:
        return await asyncio.to_thread(webhook_svc.test_org_webhook, org_id)
    except ValueError as exc:
        _handle_value_error(exc)
