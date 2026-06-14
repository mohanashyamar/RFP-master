"""API rate limiting middleware."""

from __future__ import annotations

import hashlib

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from api.errors import ErrorCode, problem_detail
from local_rag.logger import log
from local_rag.security.api_key_registry import resolve_api_key_from_headers
from local_rag.security.rate_limit.policy import RateLimitPolicyKind, rate_limit_enabled
from local_rag.security.rate_limit.service import check_rate_limit_async


def _org_id_from_request(request: Request) -> str | None:
    header = (request.headers.get("x-org-id") or "").strip()
    if header:
        return header
    parts = request.url.path.strip("/").split("/")
    if len(parts) >= 3 and parts[0] == "api" and parts[1] == "organizations":
        oid = parts[2].strip()
        return oid or None
    return None


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not rate_limit_enabled() or not request.url.path.startswith("/api"):
            return await call_next(request)
        key = resolve_api_key_from_headers(request.headers) or (
            request.client.host if request.client else "anon"
        )
        bucket = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
        org_id = _org_id_from_request(request)
        result = await check_rate_limit_async(
            kind=RateLimitPolicyKind.GENERAL,
            bucket_key=bucket,
            org_id=org_id,
        )
        if result.unavailable:
            log.error(
                "Rate limit backend unavailable path=%s bucket=%s",
                request.url.path,
                bucket,
            )
            return JSONResponse(
                status_code=503,
                content=problem_detail(
                    code=ErrorCode.SERVICE_UNAVAILABLE,
                    detail="Rate limiting is temporarily unavailable.",
                ),
            )
        if result.limited:
            client_ip = request.client.host if request.client else "unknown"
            log.warning(
                "Rate limit exceeded ip=%s path=%s bucket=%s",
                client_ip,
                request.url.path,
                bucket,
            )
            return JSONResponse(
                status_code=429,
                content=problem_detail(
                    code=ErrorCode.RATE_LIMIT_EXCEEDED,
                    detail="Rate limit exceeded.",
                ),
            )
        return await call_next(request)
