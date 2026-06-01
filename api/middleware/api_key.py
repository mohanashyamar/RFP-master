"""Optional API key gate when SMARTD_API_KEY or SMARTD_API_KEYS is set."""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from local_rag.logger import log
from local_rag.runtime.dev_mode import is_dev_mode
from local_rag.security.api_key_registry import (
    authenticate_api_key_with_registry,
    bind_request_api_key_scope,
    legacy_admin_key,
    load_scoped_api_keys,
    production_requires_api_key,
    resolve_api_key_from_headers,
)


def _exempt_paths() -> frozenset[str]:
    dev_only = {"/docs", "/redoc", "/openapi.json", "/api/dev/stack"} if is_dev_mode() else set()
    return frozenset(
        {"/api/health", "/api/health/live", "/api/health/ready", "/api/status", "/metrics"}
        | dev_only
    )


class ApiKeyMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path in _exempt_paths() or not path.startswith("/api"):
            return await call_next(request)
        registry = load_scoped_api_keys()
        legacy = legacy_admin_key()
        if not registry and not legacy:
            if production_requires_api_key():
                return JSONResponse(
                    status_code=503,
                    content={
                        "detail": (
                            "SMARTD_API_KEY or SMARTD_API_KEYS is required in production. "
                            "Set SMARTD_ALLOW_INSECURE_API=true for dev only."
                        ),
                    },
                )
            bind_request_api_key_scope(None)
            if path.startswith("/api"):
                log.warning(
                    "[security] API key scope is unset for %s — all org isolation checks are bypassed.",
                    path,
                )
            return await call_next(request)
        provided = resolve_api_key_from_headers(request.headers)
        auth = authenticate_api_key_with_registry(provided, registry=registry)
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
