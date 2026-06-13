"""Admin API key lifecycle (Postgres-backed when PROJECT_STORE=postgres)."""

from __future__ import annotations

import os
import secrets
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request

from api.errors import PROJECT_STORE_POSTGRES_REQUIRED_FOR_KEYS, raise_from_exception
from pydantic import BaseModel, Field

from api.deps.admin import require_platform_admin
from api.openapi_responses import RESPONSE_400, RESPONSE_404, RESPONSE_501, RESPONSE_503, merge_responses
from local_rag.logger import log
from local_rag.security.request_principal import get_request_principal

router = APIRouter(prefix="/api/admin/keys", tags=["admin"])


class ApiKeyCreateRequest(BaseModel):
    org_ids: list[str] = Field(default_factory=list)
    org_scope: list[str] | str | None = Field(default=None)
    label: str | None = None
    expires_at: datetime | None = None

    def resolved_org_scope(self) -> list[str] | str:
        if self.org_scope is not None:
            return self.org_scope
        if "*" in self.org_ids:
            return "*"
        return self.org_ids


class ApiKeyCreateResponse(BaseModel):
    status: str
    id: int
    key_secret: str


def _actor_context(request: Request) -> tuple[str | None, str | None]:
    client_ip = None if request.client is None else request.client.host
    return None, client_ip


def _require_postgres_key_store() -> None:
    if os.getenv("PROJECT_STORE", "").strip().lower() != "postgres":
        raise HTTPException(status_code=501, detail=PROJECT_STORE_POSTGRES_REQUIRED_FOR_KEYS)


@router.get("", responses=RESPONSE_503)
def list_api_keys(
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, Any]:
    if os.getenv("PROJECT_STORE", "").strip().lower() != "postgres":
        from local_rag.security.api_key_registry import load_scoped_api_keys

        keys = load_scoped_api_keys()
        return {"keys": [{"org_scope": sorted(scope)} for scope in keys.values()]}
    from local_rag.db.postgres import is_postgres_store_enabled
    from local_rag.security.postgres_api_keys import list_api_key_rows

    if not is_postgres_store_enabled():
        raise HTTPException(status_code=503, detail="DATABASE_URL not configured.")
    return {"keys": list_api_key_rows()}


@router.post("", responses=merge_responses(RESPONSE_501, RESPONSE_400, RESPONSE_503))
def create_api_key(
    request: Request,
    req: ApiKeyCreateRequest,
    _: Annotated[None, Depends(require_platform_admin)],
) -> ApiKeyCreateResponse:
    _require_postgres_key_store()
    from local_rag.security.api_key_cache import invalidate_api_key_cache
    from local_rag.security.postgres_api_keys import insert_api_key

    key_secret = secrets.token_urlsafe(32)
    actor_user_id, actor_ip = _actor_context(request)
    principal = get_request_principal()
    actor = getattr(principal, "user_id", None) if principal else actor_user_id
    try:
        key_id, _key_hash = insert_api_key(
            key_secret,
            req.resolved_org_scope(),
            label=req.label,
            expires_at=req.expires_at,
            actor_user_id=actor_user_id,
            actor_ip=actor_ip,
        )
    except ValueError as exc:
        log.warning("Admin API key create failed actor=%s scope=%s error=%s", actor or "api-key", req.resolved_org_scope(), exc)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    log.info("Admin API key created key_id=%s scope=%s label=%s actor=%s ip=%s", key_id, req.resolved_org_scope(), req.label, actor or "api-key", actor_ip)
    invalidate_api_key_cache()
    return ApiKeyCreateResponse(status="ok", id=key_id, key_secret=key_secret)


@router.delete("/{key_id}", responses=merge_responses(RESPONSE_501, RESPONSE_404))
def revoke_api_key(
    request: Request,
    key_id: int,
    _: Annotated[None, Depends(require_platform_admin)],
) -> dict[str, str]:
    _require_postgres_key_store()
    from local_rag.security.api_key_cache import invalidate_api_key_cache
    from local_rag.security.postgres_api_keys import revoke_api_key_by_id

    actor_user_id, actor_ip = _actor_context(request)
    principal = get_request_principal()
    actor = getattr(principal, "user_id", None) if principal else actor_user_id
    if not revoke_api_key_by_id(key_id, actor_user_id=actor_user_id, actor_ip=actor_ip):
        log.warning("Admin API key revoke failed: not found key_id=%s actor=%s", key_id, actor or "api-key")
        raise HTTPException(status_code=404, detail="API key not found.")
    log.info("Admin API key revoked key_id=%s actor=%s ip=%s", key_id, actor or "api-key", actor_ip)
    invalidate_api_key_cache()
    return {"status": "revoked"}


@router.post("/{key_id}/rotate", responses=merge_responses(RESPONSE_501, RESPONSE_404, RESPONSE_503))
def rotate_api_key(
    request: Request,
    key_id: int,
    _: Annotated[None, Depends(require_platform_admin)],
) -> ApiKeyCreateResponse:
    _require_postgres_key_store()
    from local_rag.security.api_key_cache import invalidate_api_key_cache
    from local_rag.security.postgres_api_keys import rotate_api_key_by_id

    actor_user_id, actor_ip = _actor_context(request)
    principal = get_request_principal()
    actor = getattr(principal, "user_id", None) if principal else actor_user_id
    rotated = rotate_api_key_by_id(key_id, actor_user_id=actor_user_id, actor_ip=actor_ip)
    if rotated is None:
        log.warning("Admin API key rotate failed: not found key_id=%s actor=%s", key_id, actor or "api-key")
        raise HTTPException(status_code=404, detail="API key not found.")
    new_id, new_secret, _new_hash = rotated
    log.info("Admin API key rotated old_key_id=%s new_key_id=%s actor=%s ip=%s", key_id, new_id, actor or "api-key", actor_ip)
    invalidate_api_key_cache()
    return ApiKeyCreateResponse(status="rotated", id=new_id, key_secret=new_secret)
