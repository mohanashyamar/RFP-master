"""Optional API key gate when RFP_API_KEY is set."""

from __future__ import annotations

import hmac
import os

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from local_rag.runtime.dev_mode import is_dev_mode

_API_KEY_HEADER = "X-API-Key"

def _exempt_paths() -> frozenset[str]:
    return frozenset(
        {"/api/health", "/api/status"}
        | ({"/docs", "/redoc", "/openapi.json"} if is_dev_mode() else set())
    )


def _expected_api_key() -> str:
    return os.getenv("RFP_API_KEY", "").strip()


def _api_keys_match(provided: str, expected: str) -> bool:
    """Return True iff both strings are equal, using a constant-time comparison."""
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


class ApiKeyMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path in _exempt_paths() or not path.startswith("/api"):
            return await call_next(request)
        expected = _expected_api_key()
        if not expected:
            if (
                not is_dev_mode()
                and os.getenv("RFP_ALLOW_INSECURE_API", "").strip().lower() not in ("1", "true", "yes")
            ):
                return JSONResponse(
                    status_code=503,
                    content={
                        "detail": "RFP_API_KEY is required in production. Set RFP_ALLOW_INSECURE_API=true for dev only.",
                    },
                )
            return await call_next(request)
        provided = request.headers.get(_API_KEY_HEADER, "").strip()
        if not _api_keys_match(provided, expected):
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or missing API key."},
            )
        return await call_next(request)
