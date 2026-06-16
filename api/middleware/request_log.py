"""HTTP request/response logging middleware with request-ID tracing."""

from __future__ import annotations

import contextvars
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from local_rag.logger import log, log_request_id

_SKIP_PATHS = {"/api/logs/stream", "/api/health/live", "/api/health/ready", "/health"}


def _resolve_request_id(request: Request) -> tuple[str, contextvars.Token[str | None] | None]:
    """Use CorrelationIdMiddleware ID when present; otherwise bind a standalone trace."""
    correlation_id = getattr(request.state, "correlation_id", None)
    if correlation_id:
        return str(correlation_id), None
    req_id = str(uuid.uuid4())[:12]
    return req_id, log_request_id.set(req_id)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        if request.url.path in _SKIP_PATHS:
            return await call_next(request)

        req_id, token = _resolve_request_id(request)
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        except Exception:
            log.exception(
                "Unhandled error during %s %s [req=%s]",
                request.method,
                request.url.path,
                req_id,
            )
            raise
        finally:
            elapsed_ms = round((time.perf_counter() - start) * 1000)
            if status >= 500:
                level = "error"
            elif status >= 400:
                level = "warning"
            else:
                level = "info"
            getattr(log, level)(
                "%s %s → %d  (%d ms) [req=%s]",
                request.method,
                request.url.path,
                status,
                elapsed_ms,
                req_id,
            )
            if token is not None:
                log_request_id.reset(token)
