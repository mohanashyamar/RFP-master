"""API key gate for MCP HTTP transport."""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from local_rag.security.api_key_registry import (
    authenticate_api_key,
    bind_request_api_key_scope,
    legacy_admin_key,
    load_scoped_api_keys,
    production_requires_api_key,
    resolve_api_key_from_headers,
)

_HEALTH_PATHS = frozenset({"/health"})


class McpApiKeyMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.url.path in _HEALTH_PATHS:
            return await call_next(request)
        registry = load_scoped_api_keys()
        legacy = legacy_admin_key()
        if not registry and not legacy:
            if production_requires_api_key():
                return JSONResponse(
                    status_code=503,
                    content={"detail": "SMARTD_API_KEY or SMARTD_API_KEYS is required for MCP gateway in production."},
                )
            bind_request_api_key_scope(None)
            return await call_next(request)
        provided = resolve_api_key_from_headers(request.headers)
        auth = authenticate_api_key(provided)
        if auth is None:
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or missing API key."},
            )
        bind_request_api_key_scope(auth.org_scope)
        try:
            return await call_next(request)
        finally:
            bind_request_api_key_scope(None)
