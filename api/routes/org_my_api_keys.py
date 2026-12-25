"""Member self-service personal API key routes."""

from __future__ import annotations

import os
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from api.deps.org_request import require_org_path_reader
from api.deps.org_role import require_org_member
from api.deps.api_key_scope import assert_caller_may_access_org
from api.errors import PROJECT_STORE_POSTGRES_REQUIRED_FOR_KEYS
from api.openapi_responses import RESPONSE_400, RESPONSE_404, RESPONSE_501, RESPONSE_503, merge_responses
from local_rag.logger import log
from local_rag.security.api_key_cache import invalidate_api_key_cache
from local_rag.security.request_principal import get_request_principal

router = APIRouter(prefix="/api/organizations", tags=["organizations", "my-api-keys"])


class MyApiKeyCreateRequest(BaseModel):
    label: str | None = Field(default=None, max_length=128)
    expires_at: datetime | None = None


class MyApiKeyCreateResponse(BaseModel):
    status: str
    id: int
    key_secret: str


def _require_postgres_key_store() -> None:
    if os.getenv("PROJECT_STORE", "").strip().lower() != "postgres":
        raise HTTPException(status_code=501, detail=PROJECT_STORE_POSTGRES_REQUIRED_FOR_KEYS)


def _require_jwt_principal() -> str:
    principal = get_request_principal()
    if principal is None or not principal.user_id:
        raise HTTPException(status_code=401, detail="JWT authentication required for personal API keys.")
    return principal.user_id


def require_org_path_member(org_id: str) -> str:
    assert_caller_may_access_org(org_id)
    require_org_member(org_id)
    return org_id


def _actor_ip(request: Request) -> str | None:
    return None if request.client is None else request.client.host


@router.get("/{org_id}/my-api-keys", responses=RESPONSE_503)
def list_my_org_api_keys(
    org_id: Annotated[str, Depends(require_org_path_reader)],
) -> dict[str, Any]:
    _require_postgres_key_store()
    user_id = _require_jwt_principal()
    from local_rag.security.personal_api_keys import list_user_org_api_key_rows

    return {"keys": list_user_org_api_key_rows(user_id, org_id)}


@router.post(
    "/{org_id}/my-api-keys",
    responses=merge_responses(RESPONSE_501, RESPONSE_400, RESPONSE_503),
)
def create_my_org_api_key(
    request: Request,
    org_id: Annotated[str, Depends(require_org_path_member)],
    body: MyApiKeyCreateRequest,
) -> MyApiKeyCreateResponse:
    _require_postgres_key_store()
    user_id = _require_jwt_principal()
    from local_rag.security.personal_api_keys import insert_user_org_api_key

    try:
        key_id, key_secret, _key_hash = insert_user_org_api_key(
            org_id,
            user_id=user_id,
            label=body.label,
            expires_at=body.expires_at,
            actor_user_id=user_id,
            actor_ip=_actor_ip(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    invalidate_api_key_cache()
    log.info("Personal API key created org=%s user_id=%s key_id=%s", org_id, user_id, key_id)
    return MyApiKeyCreateResponse(status="ok", id=key_id, key_secret=key_secret)


@router.delete("/{org_id}/my-api-keys/{key_id}", responses=merge_responses(RESPONSE_501, RESPONSE_404))
def revoke_my_org_api_key(
    request: Request,
    org_id: Annotated[str, Depends(require_org_path_member)],
    key_id: int,
) -> dict[str, str]:
    _require_postgres_key_store()
    user_id = _require_jwt_principal()
    from local_rag.security.personal_api_keys import revoke_user_org_api_key_by_id

    if not revoke_user_org_api_key_by_id(
        key_id,
        user_id,
        org_id,
        actor_user_id=user_id,
        actor_ip=_actor_ip(request),
    ):
        raise HTTPException(status_code=404, detail="API key not found.")
    invalidate_api_key_cache()
    return {"status": "revoked"}


@router.post(
    "/{org_id}/my-api-keys/{key_id}/rotate",
    responses=merge_responses(RESPONSE_501, RESPONSE_404, RESPONSE_503),
)
def rotate_my_org_api_key(
    request: Request,
    org_id: Annotated[str, Depends(require_org_path_member)],
    key_id: int,
) -> MyApiKeyCreateResponse:
    _require_postgres_key_store()
    user_id = _require_jwt_principal()
    from local_rag.security.personal_api_keys import rotate_user_org_api_key_by_id

    rotated = rotate_user_org_api_key_by_id(
        key_id,
        user_id,
        org_id,
        actor_user_id=user_id,
        actor_ip=_actor_ip(request),
    )
    if rotated is None:
        raise HTTPException(status_code=404, detail="API key not found.")
    new_id, key_secret, _key_hash = rotated
    invalidate_api_key_cache()
    return MyApiKeyCreateResponse(status="ok", id=new_id, key_secret=key_secret)
