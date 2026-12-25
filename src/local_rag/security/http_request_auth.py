"""Shared HTTP request authentication helpers for REST and MCP gateways."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from local_rag.security.api_key_registry import (
    ApiKeyAuthResult,
    authenticate_api_key_with_registry,
    legacy_admin_key,
    load_scoped_api_key_registries,
    resolve_api_key_from_headers,
)
from local_rag.security.jwt_auth import (
    AccessTokenClaims,
    decode_access_token,
    is_jwt_configured,
    resolve_bearer_token,
)
from local_rag.security.jwt_denylist import is_access_token_jti_denied
from local_rag.security.request_principal import RequestPrincipal, principal_from_org_roles
from local_rag.security.user_scope_cache import UserScopeSnapshot, load_user_scope_snapshot
from local_rag.security.user_store import get_user_by_id


@dataclass(frozen=True)
class BearerAuthResult:
    claims: AccessTokenClaims
    scope: frozenset[str]
    principal: RequestPrincipal


def resolve_bearer_claims(headers: Any) -> AccessTokenClaims | None:
    bearer = resolve_bearer_token(str(headers.get("Authorization") or ""))
    if not bearer or not is_jwt_configured():
        return None
    claims = decode_access_token(bearer)
    if claims is None or is_access_token_jti_denied(claims.jti):
        return None
    return claims


def _scope_from_snapshot(claims: AccessTokenClaims, snapshot: UserScopeSnapshot) -> frozenset[str] | None:
    if not snapshot.is_active:
        return None
    if snapshot.token_version != claims.token_version:
        return None
    if snapshot.is_platform_admin != claims.is_platform_admin:
        return None
    if snapshot.is_platform_admin:
        return frozenset({"*"})
    return snapshot.org_grants


def scope_from_claims(claims: AccessTokenClaims) -> frozenset[str] | None:
    snapshot = load_user_scope_snapshot(claims.user_id)
    if snapshot is None:
        return None
    return _scope_from_snapshot(claims, snapshot)


def principal_from_claims(claims: AccessTokenClaims) -> RequestPrincipal:
    user = get_user_by_id(claims.user_id)
    email = user.email if user is not None else ""
    snapshot = load_user_scope_snapshot(claims.user_id)
    return principal_from_org_roles(
        user_id=claims.user_id,
        is_platform_admin=claims.is_platform_admin,
        email=email,
        org_roles=snapshot.org_roles if snapshot is not None else None,
    )


def load_user_scope_for_claims(claims: AccessTokenClaims) -> UserScopeSnapshot | None:
    return load_user_scope_snapshot(claims.user_id)


def resolve_bearer_auth(headers: Any) -> BearerAuthResult | None:
    claims = resolve_bearer_claims(headers)
    if claims is None:
        return None
    snapshot = load_user_scope_snapshot(claims.user_id)
    if snapshot is None:
        return None
    scope = _scope_from_snapshot(claims, snapshot)
    if scope is None:
        return None
    user = get_user_by_id(claims.user_id)
    from local_rag.security.auth_policy import mfa_enrollment_required, password_change_required_for_age

    if snapshot.must_change_password or (user is not None and password_change_required_for_age(user)):
        return None
    if user is not None and mfa_enrollment_required(user):
        return None
    email = user.email if user is not None else ""
    principal = principal_from_org_roles(
        user_id=claims.user_id,
        is_platform_admin=claims.is_platform_admin,
        email=email,
        org_roles=snapshot.org_roles,
    )
    return BearerAuthResult(claims=claims, scope=scope, principal=principal)


def authenticate_api_key_headers(headers: Any) -> ApiKeyAuthResult | None:
    provided = resolve_api_key_from_headers(headers)
    if not provided:
        return None
    registry, role_maps = load_scoped_api_key_registries()
    return authenticate_api_key_with_registry(
        provided,
        registry=registry,
        role_maps=role_maps,
    )


def auth_registry_configured() -> bool:
    registry, _role_maps = load_scoped_api_key_registries()
    return bool(registry) or bool(legacy_admin_key())
