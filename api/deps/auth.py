"""Bearer JWT dependencies for auth routes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Header, HTTPException

from local_rag.security.jwt_auth import AccessTokenClaims, decode_access_token, resolve_bearer_token
from local_rag.security.jwt_denylist import is_access_token_jti_denied
from local_rag.security.user_scope_cache import load_user_scope_snapshot
from local_rag.security.user_store import User, get_user_by_id, get_user_org_grants

INVALID_OR_EXPIRED_TOKEN_DETAIL = "Invalid or expired token."


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: str
    claims: AccessTokenClaims
    email: str
    display_name: str | None
    is_platform_admin: bool
    org_grants: list[str]
    must_change_password: bool


def _validate_access_claims(claims: AccessTokenClaims) -> None:
    if is_access_token_jti_denied(claims.jti):
        raise HTTPException(status_code=401, detail="Token has been revoked.")
    snapshot = load_user_scope_snapshot(claims.user_id)
    if snapshot is None:
        raise HTTPException(status_code=401, detail=INVALID_OR_EXPIRED_TOKEN_DETAIL)
    if not snapshot.is_active:
        raise HTTPException(status_code=403, detail="Account is inactive.")
    if snapshot.token_version != claims.token_version:
        raise HTTPException(status_code=401, detail=INVALID_OR_EXPIRED_TOKEN_DETAIL)
    if snapshot.is_platform_admin != claims.is_platform_admin:
        raise HTTPException(status_code=401, detail=INVALID_OR_EXPIRED_TOKEN_DETAIL)


def require_authenticated_user(
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> AuthenticatedUser:
    token = resolve_bearer_token(authorization)
    if not token:
        raise HTTPException(status_code=401, detail="Bearer token required.")
    claims = decode_access_token(token)
    if claims is None:
        raise HTTPException(status_code=401, detail=INVALID_OR_EXPIRED_TOKEN_DETAIL)
    _validate_access_claims(claims)
    user = get_user_by_id(claims.user_id)
    if user is None:
        raise HTTPException(status_code=401, detail=INVALID_OR_EXPIRED_TOKEN_DETAIL)
    org_grants = get_user_org_grants(claims.user_id)
    return AuthenticatedUser(
        user_id=user.id,
        claims=claims,
        email=user.email,
        display_name=user.display_name,
        is_platform_admin=user.is_platform_admin,
        org_grants=org_grants,
        must_change_password=user.must_change_password,
    )
