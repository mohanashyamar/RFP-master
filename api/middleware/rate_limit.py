"""API rate limiting middleware."""

from __future__ import annotations

import hashlib

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from api.errors import ErrorCode, problem_detail
from local_rag.security.api_key_registry import resolve_api_key_from_headers
from local_rag.security.rate_limit.policy import RateLimitPolicyKind, rate_limit_enabled
from local_rag.security.rate_limit.service import check_rate_limit


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not rate_limit_enabled() or not request.url.path.startswith("/api"):
            return await call_next(request)
        key = resolve_api_key_from_headers(request.headers) or (
            request.client.host if request.client else "anon"
        )
        bucket = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
        result = check_rate_limit(kind=RateLimitPolicyKind.GENERAL, bucket_key=bucket)
        if result.unavailable:
            return JSONResponse(
                status_code=503,
                content=problem_detail(
                    code=ErrorCode.SERVICE_UNAVAILABLE,
                    detail="Rate limiting is temporarily unavailable.",
                ),
            )
        if result.limited:
            return JSONResponse(
                status_code=429,
                content=problem_detail(
                    code=ErrorCode.RATE_LIMIT_EXCEEDED,
                    detail="Rate limit exceeded.",
                ),
            )
        return await call_next(request)
