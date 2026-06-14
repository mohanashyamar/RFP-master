"""Organization self-service API key routes."""

from __future__ import annotations

import os
import secrets
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from api.deps.org_request import require_org_path_admin
from api.errors import PROJECT_STORE_POSTGRES_REQUIRED_FOR_KEYS
from api.openapi_responses import RESPONSE_400, RESPONSE_404, RESPONSE_501, RESPONSE_503, merge_responses
from local_rag.logger import log
from local_rag.security.org_roles import API_KEY_ROLES
from local_rag.security.request_principal import get_request_principal

router = APIRouter(prefix="/api/organizations", tags=["organizations", "api-keys"])


class OrgApiKeyCreateRequest(BaseModel):
    label: str | None = Field(default=None, max_length=128)
    role: str = Field(default="member")
    expires_at: datetime | None = None


class OrgApiKeyCreateResponse(BaseModel):
    status: str
    id: int
    key_secret: str
    role: str


def _actor_context(request: Request) -> tuple[str | None, str | None]:
    client_ip = None if request.client is None else request.client.host
    return None, client_ip


def _require_postgres_key_store() -> None:
    if os.getenv("PROJECT_STORE", "").strip().lower() != "postgres":
        raise HTTPException(status_code=501, detail=PROJECT_STORE_POSTGRES_REQUIRED_FOR_KEYS)


def _validate_role(role: str) -> str:
    value = (role or "member").strip().lower()
    if value not in API_KEY_ROLES:
        raise HTTPException(status_code=400, detail=f"role must be one of: {sorted(API_KEY_ROLES)}")
    return value


@router.get("/{org_id}/api-keys", responses=RESPONSE_503)
def list_org_api_keys(
    org_id: Annotated[str, Depends(require_org_path_admin)],
) -> dict[str, Any]:
    _require_postgres_key_store()
    from local_rag.db.postgres import is_postgres_store_enabled
    from local_rag.security.postgres_api_keys import list_org_api_key_rows

    if not is_postgres_store_enabled():
        raise HTTPException(status_code=503, detail="DATABASE_URL not configured.")
    return {"keys": list_org_api_key_rows(org_id)}


@router.post(
    "/{org_id}/api-keys",
    responses=merge_responses(RESPONSE_501, RESPONSE_400, RESPONSE_503),
)
def create_org_api_key(
    request: Request,
    org_id: Annotated[str, Depends(require_org_path_admin)],
    body: OrgApiKeyCreateRequest,
) -> OrgApiKeyCreateResponse:
    _require_postgres_key_store()
    from local_rag.security.api_key_cache import invalidate_api_key_cache
    from local_rag.security.postgres_api_keys import insert_org_api_key

    role = _validate_role(body.role)
    key_secret = secrets.token_urlsafe(32)
    actor_user_id, actor_ip = _actor_context(request)
    principal = get_request_principal()
    actor = getattr(principal, "user_id", None) if principal else actor_user_id
    try:
        key_id, _key_hash = insert_org_api_key(
            key_secret,
            org_id,
            role=role,
            label=body.label,
            expires_at=body.expires_at,
            actor_user_id=actor_user_id,
            actor_ip=actor_ip,
        )
    except ValueError as exc:
        log.warning(
            "Org API key create failed org=%s actor=%s error=%s",
            org_id,
            actor or "api-key",
            exc,
        )
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    log.info(
        "Org API key created org=%s key_id=%s role=%s actor=%s",
        org_id,
        key_id,
        role,
        actor or "api-key",
    )
    invalidate_api_key_cache()
    return OrgApiKeyCreateResponse(status="ok", id=key_id, key_secret=key_secret, role=role)


@router.delete("/{org_id}/api-keys/{key_id}", responses=merge_responses(RESPONSE_501, RESPONSE_404))
def revoke_org_api_key(
    request: Request,
    org_id: Annotated[str, Depends(require_org_path_admin)],
    key_id: int,
) -> dict[str, str]:
    _require_postgres_key_store()
    from local_rag.security.api_key_cache import invalidate_api_key_cache
    from local_rag.security.postgres_api_keys import revoke_org_api_key_by_id

    actor_user_id, actor_ip = _actor_context(request)
    principal = get_request_principal()
    actor = getattr(principal, "user_id", None) if principal else actor_user_id
    if not revoke_org_api_key_by_id(key_id, org_id, actor_user_id=actor_user_id, actor_ip=actor_ip):
        raise HTTPException(status_code=404, detail="API key not found for this organization.")
    log.info("Org API key revoked org=%s key_id=%s actor=%s", org_id, key_id, actor or "api-key")
    invalidate_api_key_cache()
    return {"status": "revoked"}


@router.post(
    "/{org_id}/api-keys/{key_id}/rotate",
    responses=merge_responses(RESPONSE_501, RESPONSE_404, RESPONSE_503),
)
def rotate_org_api_key(
    request: Request,
    org_id: Annotated[str, Depends(require_org_path_admin)],
    key_id: int,
) -> OrgApiKeyCreateResponse:
    _require_postgres_key_store()
    from local_rag.security.api_key_cache import invalidate_api_key_cache
    from local_rag.security.postgres_api_keys import list_org_api_key_rows, rotate_org_api_key_by_id

    actor_user_id, actor_ip = _actor_context(request)
    principal = get_request_principal()
    actor = getattr(principal, "user_id", None) if principal else actor_user_id
    rotated = rotate_org_api_key_by_id(key_id, org_id, actor_user_id=actor_user_id, actor_ip=actor_ip)
    if rotated is None:
        raise HTTPException(status_code=404, detail="API key not found for this organization.")
    new_id, new_secret, _new_hash = rotated
    role = "member"
    for row in list_org_api_key_rows(org_id):
        if int(row["id"]) == int(new_id):
            role = str(row.get("role") or "member")
            break
    log.info(
        "Org API key rotated org=%s old_key_id=%s new_key_id=%s actor=%s",
        org_id,
        key_id,
        new_id,
        actor or "api-key",
    )
    invalidate_api_key_cache()
    return OrgApiKeyCreateResponse(status="rotated", id=new_id, key_secret=new_secret, role=role)
