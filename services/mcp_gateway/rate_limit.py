"""Per-key rate limiting for MCP HTTP requests."""

from __future__ import annotations

import hashlib

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from local_rag.security.api_key_registry import resolve_api_key_from_headers
from local_rag.security.rate_limit.policy import RateLimitPolicyKind, rate_limit_enabled
from local_rag.security.rate_limit.service import check_rate_limit_async
from local_rag.security.request_principal import get_request_principal

_HEALTH_PATHS = frozenset({"/health"})


def _rate_limit_bucket(request: Request) -> str:
    principal = get_request_principal()
    if principal is not None and principal.user_id:
        return hashlib.sha256(f"user:{principal.user_id}".encode("utf-8")).hexdigest()[:24]
    api_key = resolve_api_key_from_headers(request.headers)
    if api_key:
        return hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:24]
    host = request.client.host if request.client else "anon"
    return hashlib.sha256(host.encode("utf-8")).hexdigest()[:24]


def _org_id_from_request(request: Request) -> str | None:
    header = str(request.headers.get("x-org-id") or "").strip()
    return header or None


class McpRateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.url.path in _HEALTH_PATHS or not rate_limit_enabled():
            return await call_next(request)
        bucket = _rate_limit_bucket(request)
        org_id = _org_id_from_request(request)
        result = await check_rate_limit_async(
            kind=RateLimitPolicyKind.MCP_TOOL,
            bucket_key=bucket,
            org_id=org_id,
        )
        if result.unavailable:
            return JSONResponse(
                status_code=503,
                content={"detail": "Rate limiting temporarily unavailable."},
            )
        if result.limited:
            return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded."})
        return await call_next(request)
