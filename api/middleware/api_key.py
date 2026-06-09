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
    bind_request_api_key_scope,
    legacy_admin_key,
    load_scoped_api_keys,
    production_requires_api_key,
    resolve_api_key_from_headers,
)
from local_rag.security.jwt_auth import AccessTokenClaims, decode_access_token, is_jwt_configured, resolve_bearer_token
from local_rag.security.jwt_denylist import is_access_token_jti_denied
from local_rag.security.request_principal import RequestPrincipal, bind_request_principal, reset_request_principal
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
        "/api/auth/refresh",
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
        }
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


def _resolve_scope_from_bearer(headers: object) -> frozenset[str] | None:
    bearer = resolve_bearer_token(str(headers.get("Authorization") or ""))
    if not bearer or not is_jwt_configured():
        return None
    claims = decode_access_token(bearer)
    if claims is None or is_access_token_jti_denied(claims.jti):
        return None
    snapshot = load_user_scope_snapshot(claims.user_id)
    if snapshot is None:
        return None
    return _scope_from_snapshot(claims, snapshot)


def _principal_from_bearer(authorization: str | None) -> RequestPrincipal | None:
    bearer = resolve_bearer_token(authorization)
    if not bearer:
        return None
    claims = decode_access_token(bearer)
    if claims is None:
        return None
    user = get_user_by_id(claims.user_id)
    email = user.email if user is not None else ""
    return RequestPrincipal(
        user_id=claims.user_id,
        is_platform_admin=claims.is_platform_admin,
        email=email,
    )


def _password_change_required_response(path: str, authorization: str | None) -> JSONResponse | None:
    bearer = resolve_bearer_token(authorization)
    if not bearer or path in _password_change_allowed_paths():
        return None
    claims = decode_access_token(bearer)
    if claims is None:
        return None
    snapshot = load_user_scope_snapshot(claims.user_id)
    if snapshot is None or not snapshot.must_change_password:
        return None
    return JSONResponse(
        status_code=403,
        content={
            "detail": "Password change required.",
            "code": "must_change_password",
        },
    )


def _missing_api_key_response() -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={
            "detail": (
                "SMARTD_API_KEY or SMARTD_API_KEYS is required in production. "
                "Set SMARTD_ALLOW_INSECURE_API=true for dev only."
            ),
        },
    )


class ApiKeyMiddleware(BaseHTTPMiddleware):
    async def _dispatch_with_scope(
        self,
        request: Request,
        call_next,
        scope: frozenset[str] | None,
        *,
        principal: RequestPrincipal | None = None,
    ) -> Response:
        bind_request_api_key_scope(scope)
        principal_token = bind_request_principal(principal)
        usage_token = bind_usage_accumulator(UsageAccumulator())
        try:
            return await call_next(request)
        finally:
            reset_usage_accumulator(usage_token)
            reset_request_principal(principal_token)
            bind_request_api_key_scope(None)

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
        bearer_scope = _resolve_scope_from_bearer(request.headers)
        if bearer_scope is None:
            return JSONResponse(
                status_code=401,
                content={"detail": INVALID_OR_EXPIRED_TOKEN_DETAIL},
            )
        password_block = _password_change_required_response(
            request.url.path,
            request.headers.get("Authorization"),
        )
        if password_block is not None:
            return password_block
        principal = _principal_from_bearer(request.headers.get("Authorization"))
        return await self._dispatch_with_scope(
            request,
            call_next,
            bearer_scope,
            principal=principal,
        )

    async def _handle_api_key_auth(self, request: Request, call_next) -> Response:
        registry = load_scoped_api_keys()
        legacy = legacy_admin_key()
        path = request.url.path
        if not registry and not legacy:
            if production_requires_api_key():
                return _missing_api_key_response()
            if path.startswith("/api"):
                log.warning(
                    "[security] API key scope is unset for %s — all org isolation checks are bypassed.",
                    path,
                )
            return await self._dispatch_with_scope(request, call_next, None)
        provided = resolve_api_key_from_headers(request.headers)
        auth = authenticate_api_key_with_registry(provided, registry=registry)
        if auth is None:
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or missing API key."},
            )
        return await self._dispatch_with_scope(request, call_next, auth.org_scope)

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        metrics_response = await self._handle_metrics(request, call_next)
        if metrics_response is not None:
            return metrics_response
        if path in _exempt_paths() or not path.startswith("/api"):
            return await call_next(request)
        bearer_response = await self._handle_bearer_auth(request, call_next)
        if bearer_response is not None:
            return bearer_response
        return await self._handle_api_key_auth(request, call_next)
