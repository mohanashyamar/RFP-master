"""Optional API key gate when SMARTD_API_KEY or SMARTD_API_KEYS is set."""

from __future__ import annotations

import hmac
import os

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from api.deps.auth import INVALID_OR_EXPIRED_TOKEN_DETAIL
from local_rag.logger import log
from local_rag.runtime.dev_mode import is_dev_mode
from local_rag.runtime.security_flags import get_runtime_security_flags
from local_rag.security.api_key_registry import (
    authenticate_api_key_with_registry,
    bind_request_api_key_org_roles,
    bind_request_api_key_scope,
    legacy_admin_key,
    load_scoped_api_key_registries,
    production_requires_api_key,
    resolve_api_key_from_headers,
)
from local_rag.security.jwt_auth import AccessTokenClaims, decode_access_token, is_jwt_configured, resolve_bearer_token
from local_rag.security.jwt_denylist import is_access_token_jti_denied
from local_rag.security.request_principal import (
    RequestPrincipal,
    bind_request_principal,
    principal_from_org_roles,
    reset_request_principal,
)
from local_rag.security.user_scope_cache import UserScopeSnapshot, load_user_scope_snapshot
from local_rag.security.user_store import get_user_by_id
from local_rag.telemetry.usage import UsageAccumulator, bind_usage_accumulator, reset_usage_accumulator

_PRODUCTION_PROFILES = frozenset({"prod", "production", "staging"})


def _metrics_requires_auth() -> bool:
    flags = get_runtime_security_flags()
    if flags.profile_name in _PRODUCTION_PROFILES:
        return True
    return bool(os.getenv("METRICS_AUTH_TOKEN", "").strip())


def _metrics_authorized(request: Request) -> bool:
    expected = os.getenv("METRICS_AUTH_TOKEN", "").strip()
    if not expected:
        return False
    authorization = str(request.headers.get("Authorization") or "")
    if authorization.lower().startswith("bearer "):
        provided = authorization[7:].strip()
        return hmac.compare_digest(provided, expected)
    provided = str(request.headers.get("X-Metrics-Token") or "")
    return bool(provided) and hmac.compare_digest(provided, expected)


def _exempt_paths() -> frozenset[str]:
    dev_only = {"/docs", "/redoc", "/openapi.json", "/api/dev/stack"} if is_dev_mode() else set()
    paths = {
        "/api/health/live",
        "/api/health/ready",
        "/api/auth/login",
        "/api/auth/login/vendor",
        "/api/auth/login/org",
        "/api/auth/trial",
        "/api/auth/refresh",
        "/api/auth/logout",
        "/api/auth/sso/callback",
        "/api/auth/sso/exchange",
        "/api/auth/social/providers",
        "/api/auth/social/callback",
        "/api/auth/social/exchange",
        "/api/auth/social/link/preview",
        "/api/auth/social/link/confirm",
        "/api/auth/social/verify-email/preview",
        "/api/auth/social/verify-email/send",
        "/api/auth/social/verify-email/confirm",
        "/api/auth/invitations/preview",
        "/api/auth/invitations/accept",
        "/api/auth/public-config",
        "/api/auth/lookup",
        "/api/auth/signup",
        "/api/auth/signup/verify",
        "/api/auth/signup/resend",
        "/api/auth/forgot-password",
        "/api/auth/reset-password",
        "/api/auth/otp/request",
        "/api/auth/otp/verify",
        "/api/auth/passkeys/login/options",
        "/api/auth/passkeys/login/verify",
    }
    if not _metrics_requires_auth():
        paths.add("/metrics")
    return frozenset(paths | dev_only)


def _password_change_allowed_paths() -> frozenset[str]:
    return frozenset(
        {
            "/api/auth/change-password",
            "/api/auth/me",
            "/api/auth/logout",
            "/api/auth/login",
            "/api/auth/login/vendor",
            "/api/auth/login/org",
            "/api/auth/refresh",
            "/api/auth/mfa/status",
            "/api/auth/mfa/setup",
            "/api/auth/mfa/confirm",
        }
    )


def _mfa_enrollment_required_response(
    path: str,
    claims: AccessTokenClaims,
) -> JSONResponse | None:
    if path in _password_change_allowed_paths():
        return None
    from local_rag.security.auth_policy import mfa_enrollment_required
    from local_rag.security.user_store import get_user_by_id

    user = get_user_by_id(claims.user_id)
    if user is None or not mfa_enrollment_required(user):
        return None
    return JSONResponse(
        status_code=403,
        content={
            "detail": "MFA enrollment required.",
            "code": "mfa_enrollment_required",
        },
    )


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


def _resolve_bearer_claims(headers: object) -> AccessTokenClaims | None:
    """Decode and validate bearer token once; return claims or None on any failure."""
    bearer = resolve_bearer_token(str(headers.get("Authorization") or ""))
    if not bearer or not is_jwt_configured():
        return None
    claims = decode_access_token(bearer)
    if claims is None or is_access_token_jti_denied(claims.jti):
        return None
    return claims


def _scope_from_claims(claims: AccessTokenClaims) -> frozenset[str] | None:
    snapshot = load_user_scope_snapshot(claims.user_id)
    if snapshot is None:
        return None
    return _scope_from_snapshot(claims, snapshot)


def _principal_from_claims(claims: AccessTokenClaims) -> RequestPrincipal:
    user = get_user_by_id(claims.user_id)
    email = user.email if user is not None else ""
    snapshot = load_user_scope_snapshot(claims.user_id)
    return principal_from_org_roles(
        user_id=claims.user_id,
        is_platform_admin=claims.is_platform_admin,
        email=email,
        org_roles=snapshot.org_roles if snapshot is not None else None,
    )


def _password_change_required_response(
    path: str,
    claims: AccessTokenClaims,
) -> JSONResponse | None:
    if path in _password_change_allowed_paths():
        return None
    snapshot = load_user_scope_snapshot(claims.user_id)
    if snapshot is None:
        return None
    must_change = bool(snapshot.must_change_password)
    if not must_change:
        from local_rag.security.auth_policy import password_change_required_for_age

        user = get_user_by_id(claims.user_id)
        if user is not None and password_change_required_for_age(user):
            must_change = True
    if not must_change:
        return None
    return JSONResponse(
        status_code=403,
        content={
            "detail": "Password change required.",
            "code": "must_change_password",
        },
    )


_WRITE_METHODS = frozenset({"PUT", "PATCH", "DELETE"})
_READ_LIKE_POST_SUFFIXES = (
    "/search",
    "/query",
    "/generate",
    "/test-search",
    "/test_search",
)


def _is_api_mutation(request: Request) -> bool:
    method = request.method.upper()
    path = request.url.path.rstrip("/")
    if method in _WRITE_METHODS:
        return True
    if method != "POST":
        return False
    return not any(path.endswith(suffix) for suffix in _READ_LIKE_POST_SUFFIXES)


def _unauthenticated_mutation_response(request: Request) -> JSONResponse | None:
    if not request.url.path.startswith("/api") or not _is_api_mutation(request):
        return None
    if get_runtime_security_flags().allow_insecure_api:
        return None
    return JSONResponse(
        status_code=401,
        content={"detail": "Authentication required for API mutations."},
    )


def _missing_api_key_response() -> JSONResponse:
    log.error(
        "[security] Production API key registry is empty. "
        "Configure Postgres-backed API keys or SMARTD_API_KEYS. "
        "SMARTD_ALLOW_INSECURE_API is for non-production only."
    )
    return JSONResponse(
        status_code=401,
        content={"detail": "Authentication required."},
    )


class ApiKeyMiddleware(BaseHTTPMiddleware):
    async def _dispatch_with_scope(
        self,
        request: Request,
        call_next,
        scope: frozenset[str] | None,
        *,
        principal: RequestPrincipal | None = None,
        org_roles: dict[str, str] | None = None,
    ) -> Response:
        bind_request_api_key_scope(scope)
        bind_request_api_key_org_roles(org_roles)
        principal_token = bind_request_principal(principal)
        usage_token = bind_usage_accumulator(UsageAccumulator())
        try:
            return await call_next(request)
        finally:
            reset_usage_accumulator(usage_token)
            reset_request_principal(principal_token)
            bind_request_api_key_scope(None)
            bind_request_api_key_org_roles(None)

    async def _handle_metrics(self, request: Request, call_next) -> Response | None:
        if request.url.path != "/metrics" or not _metrics_requires_auth():
            return None
        if not _metrics_authorized(request):
            return JSONResponse(
                status_code=401,
                content={"detail": "Metrics token required."},
            )
        return await call_next(request)

    async def _handle_bearer_auth(self, request: Request, call_next) -> Response | None:
        bearer = resolve_bearer_token(request.headers.get("Authorization"))
        if not bearer:
            return None
        claims = _resolve_bearer_claims(request.headers)
        if claims is None:
            log.warning(
                "[security] Bearer token rejected path=%s ip=%s",
                request.url.path,
                request.client.host if request.client else "unknown",
            )
            return JSONResponse(
                status_code=401,
                content={"detail": INVALID_OR_EXPIRED_TOKEN_DETAIL},
            )
        bearer_scope = _scope_from_claims(claims)
        if bearer_scope is None:
            log.warning(
                "[security] Bearer scope resolution failed user_id=%s path=%s",
                claims.user_id,
                request.url.path,
            )
            return JSONResponse(
                status_code=401,
                content={"detail": INVALID_OR_EXPIRED_TOKEN_DETAIL},
            )
        password_block = _password_change_required_response(request.url.path, claims)
        if password_block is not None:
            return password_block
        mfa_block = _mfa_enrollment_required_response(request.url.path, claims)
        if mfa_block is not None:
            return mfa_block
        principal = _principal_from_claims(claims)
        return await self._dispatch_with_scope(
            request,
            call_next,
            bearer_scope,
            principal=principal,
        )

    async def _handle_api_key_auth(self, request: Request, call_next) -> Response:
        registry, role_maps = load_scoped_api_key_registries()
        legacy = legacy_admin_key()
        path = request.url.path
        if not registry and not legacy:
            if production_requires_api_key():
                return _missing_api_key_response()
            mutation_block = _unauthenticated_mutation_response(request)
            if mutation_block is not None:
                return mutation_block
            if path.startswith("/api"):
                log.warning(
                    "[security] API key scope is unset for %s — all org isolation checks are bypassed.",
                    path,
                )
            return await self._dispatch_with_scope(request, call_next, None)
        provided = resolve_api_key_from_headers(request.headers)
        auth = authenticate_api_key_with_registry(
            provided,
            registry=registry,
            role_maps=role_maps,
        )
        if auth is None:
            client_ip = request.client.host if request.client else "unknown"
            key_hint = (provided or "")[:6] or "none"
            log.warning(
                "[security] API key rejected path=%s ip=%s key_prefix=%s...",
                path, client_ip, key_hint,
            )
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or missing API key."},
            )
        return await self._dispatch_with_scope(
            request,
            call_next,
            auth.org_scope,
            org_roles=auth.org_roles,
        )

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        metrics_response = await self._handle_metrics(request, call_next)
        if metrics_response is not None:
            return metrics_response
        is_public_social_authorize = (
            path.startswith("/api/auth/social/") and path.endswith("/authorize")
        )
        if (
            path in _exempt_paths()
            or path.startswith("/api/auth/sso/")
            or is_public_social_authorize
            or not path.startswith("/api")
        ):
            return await call_next(request)
        bearer_response = await self._handle_bearer_auth(request, call_next)
        if bearer_response is not None:
            return bearer_response
        return await self._handle_api_key_auth(request, call_next)
