"""Optional API key gate when RFP_API_KEY is set."""

from __future__ import annotations

import hmac
import os

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from local_rag.runtime.dev_mode import is_dev_mode

_API_KEY_HEADER = "X-API-Key"

# Computed once at module load — dev_mode and RFP_API_KEY are process-wide constants.
_EXEMPT_PATHS: frozenset[str] = frozenset(
    {"/api/health", "/api/status"}
    | ({"/docs", "/redoc", "/openapi.json"} if is_dev_mode() else set())
)
_EXPECTED_API_KEY: str = os.getenv("RFP_API_KEY", "").strip()


def _api_keys_match(provided: str, expected: str) -> bool:
    """Return True iff both strings are equal, using a constant-time comparison."""
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


class ApiKeyMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not _EXPECTED_API_KEY:
            return await call_next(request)
        path = request.url.path
        if path in _EXEMPT_PATHS or not path.startswith("/api"):
            return await call_next(request)
        provided = request.headers.get(_API_KEY_HEADER, "").strip()
        if not _api_keys_match(provided, _EXPECTED_API_KEY):
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or missing API key."},
            )
        return await call_next(request)
