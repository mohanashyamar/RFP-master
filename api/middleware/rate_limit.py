"""Redis token-bucket rate limiting."""

from __future__ import annotations

import hashlib
import os
import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from api.middleware.redis_client import get_redis_client
from local_rag.security.api_key_registry import resolve_api_key_from_headers


def _enabled() -> bool:
    return bool(os.getenv("REDIS_URL", "").strip()) and os.getenv("RATE_LIMIT_ENABLED", "1") != "0"


def _limit_per_minute() -> int:
    raw = os.getenv("RATE_LIMIT_PER_MINUTE", "120").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 120


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not _enabled() or not request.url.path.startswith("/api"):
            return await call_next(request)
        key = resolve_api_key_from_headers(request.headers) or request.client.host if request.client else "anon"
        bucket = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
        try:
            client = get_redis_client()
            if client is None:
                return await call_next(request)
            now_min = int(time.time() // 60)
            redis_key = f"ratelimit:{bucket}:{now_min}"
            count = client.incr(redis_key)
            if count == 1:
                client.expire(redis_key, 70)
            if count > _limit_per_minute():
                return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded."})
        except Exception:
            pass
        return await call_next(request)
