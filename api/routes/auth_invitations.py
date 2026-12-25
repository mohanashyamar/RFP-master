"""Public invitation preview and acceptance routes."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, Field

from api.deps.client_ip import resolve_client_ip
from api.openapi_responses import RESPONSE_400, RESPONSE_401, RESPONSE_429, RESPONSE_503, merge_responses
from api.services.org_invitation_service import (
    InvitationRejected,
    accept_invitation,
    preview_invitation,
)
from local_rag.db.postgres import is_postgres_store_enabled
from local_rag.security.jwt_auth import decode_access_token, is_jwt_configured, resolve_bearer_token
from local_rag.security.jwt_denylist import is_access_token_jti_denied
from local_rag.security.rate_limit.policy import RateLimitPolicyKind
from local_rag.security.rate_limit.service import check_rate_limit

router = APIRouter(prefix="/api/auth/invitations", tags=["auth", "invitations"])


class PreviewInvitationRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)


class AcceptInvitationRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)
    password: str | None = Field(default=None, max_length=256)
    display_name: str | None = Field(default=None, max_length=120)


def _require_postgres() -> None:
    if not is_postgres_store_enabled():
        raise HTTPException(status_code=503, detail="Identity database is not configured.")


def _enforce_invitation_rate_limit(request: Request) -> None:
    client_ip = resolve_client_ip(request)
    limit = check_rate_limit(
        kind=RateLimitPolicyKind.INVITATION_PUBLIC,
        bucket_key=f"invite-ip:{client_ip}",
    )
    if limit.unavailable:
        raise HTTPException(
            status_code=503,
            detail="Invitation verification is temporarily unavailable. Try again shortly.",
        )
    if limit.limited:
        raise HTTPException(
            status_code=429,
            detail="Too many invitation requests from this network. Wait a minute and try again.",
        )


def _optional_authenticated_user_id(authorization: str | None) -> str | None:
    bearer = resolve_bearer_token(authorization)
    if not bearer or not is_jwt_configured():
        return None
    claims = decode_access_token(bearer)
    if claims is None or is_access_token_jti_denied(claims.jti):
        return None
    return claims.user_id


@router.post(
    "/preview",
    responses=merge_responses(RESPONSE_400, RESPONSE_429, RESPONSE_503),
)
def preview_invitation_api(request: Request, body: PreviewInvitationRequest) -> dict[str, Any]:
    _require_postgres()
    _enforce_invitation_rate_limit(request)
    try:
        return preview_invitation(body.token)
    except InvitationRejected as exc:
        if exc.code:
            raise HTTPException(
                status_code=exc.status_code,
                detail={"code": exc.code, "detail": exc.detail, **exc.extra},
            ) from exc
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post(
    "/accept",
    responses=merge_responses(RESPONSE_400, RESPONSE_401, RESPONSE_429, RESPONSE_503),
)
def accept_invitation_api(
    request: Request,
    body: AcceptInvitationRequest,
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> dict[str, Any]:
    _require_postgres()
    _enforce_invitation_rate_limit(request)
    authenticated_user_id = _optional_authenticated_user_id(authorization)
    try:
        result = accept_invitation(
            body.token,
            password=body.password,
            display_name=body.display_name,
            authenticated_user_id=authenticated_user_id,
        )
        from local_rag.db.audit import audit_auth_event

        audit_auth_event(
            action="invite_accept",
            user_id=str(result.get("user_id") or authenticated_user_id or "") or None,
            org_id=str(result.get("org_id") or "") or None,
            actor_ip=resolve_client_ip(request),
        )
        return result
    except InvitationRejected as exc:
        if exc.code:
            raise HTTPException(
                status_code=exc.status_code,
                detail={"code": exc.code, "detail": exc.detail, **exc.extra},
            ) from exc
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
