"""JWT and API key gate for MCP HTTP transport."""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from api.deps.auth import INVALID_OR_EXPIRED_TOKEN_DETAIL
from local_rag.logger import log
from local_rag.security.api_key_registry import (
    bind_request_api_key_org_roles,
    bind_request_api_key_scope,
    legacy_admin_key,
    production_requires_api_key,
    resolve_api_key_from_headers,
)
from local_rag.security.auth_policy import mfa_enrollment_required, password_change_required_for_age
from local_rag.security.http_request_auth import (
    auth_registry_configured,
    authenticate_api_key_headers,
    load_user_scope_for_claims,
    resolve_bearer_auth,
    resolve_bearer_claims,
)
from local_rag.security.request_principal import RequestPrincipal, bind_request_principal, reset_request_principal

_HEALTH_PATHS = frozenset({"/health"})


class McpAuthMiddleware(BaseHTTPMiddleware):
    """Authenticate MCP HTTP requests via Bearer JWT or X-API-Key."""

    async def dispatch(self, request: Request, call_next):
        if request.url.path in _HEALTH_PATHS:
            return await call_next(request)
        if not auth_registry_configured() and not legacy_admin_key():
            if production_requires_api_key():
                return JSONResponse(
                    status_code=503,
                    content={"detail": "Postgres-backed API keys or SMARTD_API_KEY is required for MCP gateway in production."},
                )
            return await self._dispatch_authenticated(request, call_next, scope=None, principal=None, org_roles=None)
        authorization = str(request.headers.get("Authorization") or "").strip()
        if authorization.lower().startswith("bearer "):
            return await self._dispatch_bearer(request, call_next)
        return await self._dispatch_api_key(request, call_next)

    async def _dispatch_bearer(self, request: Request, call_next) -> Response:
        claims = resolve_bearer_claims(request.headers)
        if claims is None:
            log.warning(
                "[security] MCP bearer token rejected path=%s ip=%s",
                request.url.path,
                request.client.host if request.client else "unknown",
            )
            return JSONResponse(status_code=401, content={"detail": INVALID_OR_EXPIRED_TOKEN_DETAIL})
        snapshot = load_user_scope_for_claims(claims)
        if snapshot is not None and snapshot.is_active and snapshot.token_version == claims.token_version:
            if snapshot.must_change_password:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Password change required.", "code": "must_change_password"},
                )
            from local_rag.security.user_store import get_user_by_id

            user = get_user_by_id(claims.user_id)
            if user is not None and password_change_required_for_age(user):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Password change required.", "code": "must_change_password"},
                )
            if user is not None and mfa_enrollment_required(user):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "MFA enrollment required.", "code": "mfa_enrollment_required"},
                )
        bearer = resolve_bearer_auth(request.headers)
        if bearer is None:
            return JSONResponse(status_code=401, content={"detail": INVALID_OR_EXPIRED_TOKEN_DETAIL})
        return await self._dispatch_authenticated(request, call_next,
            scope=bearer.scope,
            principal=bearer.principal,
            org_roles=None,
        )

    async def _dispatch_api_key(self, request: Request, call_next) -> Response:
        provided = resolve_api_key_from_headers(request.headers)
        auth = authenticate_api_key_headers(request.headers)
        if auth is None:
            client_ip = request.client.host if request.client else "unknown"
            key_hint = (provided or "")[:6] or "none"
            log.warning(
                "[security] MCP API key rejected path=%s ip=%s key_prefix=%s...",
                request.url.path,
                client_ip,
                key_hint,
            )
            return JSONResponse(status_code=401, content={"detail": "Invalid or missing API key."})
        return await self._dispatch_authenticated(request, call_next,
            scope=auth.org_scope,
            principal=None,
            org_roles=auth.org_roles,
        )

    async def _dispatch_authenticated(self, request: Request, call_next,
        *,
        scope: frozenset[str] | None,
        principal: RequestPrincipal | None,
        org_roles: dict[str, str] | None,
    ) -> Response:
        bind_request_api_key_scope(scope)
        bind_request_api_key_org_roles(org_roles)
        principal_token = bind_request_principal(principal)
        try:
            return await call_next(request)
        finally:
            reset_request_principal(principal_token)
            bind_request_api_key_scope(None)
            bind_request_api_key_org_roles(None)


# Backward-compatible alias for imports.
McpApiKeyMiddleware = McpAuthMiddleware

