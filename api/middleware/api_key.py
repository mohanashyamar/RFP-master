"""Optional API key gate when RFP_API_KEY is set."""

from __future__ import annotations

import os

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

_API_KEY_HEADER = "X-API-Key"
_EXEMPT_PATHS = frozenset({"/api/health", "/api/status", "/docs", "/redoc", "/openapi.json"})


def _expected_api_key() -> str:
    return os.getenv("RFP_API_KEY", "").strip()


class ApiKeyMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        expected = _expected_api_key()
        if not expected:
            return await call_next(request)
        path = request.url.path
        if path in _EXEMPT_PATHS or not path.startswith("/api"):
            return await call_next(request)
        provided = request.headers.get(_API_KEY_HEADER, "").strip()
        if provided != expected:
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or missing API key."},
            )
        return await call_next(request)
