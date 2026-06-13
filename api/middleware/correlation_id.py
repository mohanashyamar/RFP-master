"""Attach correlation IDs to requests and responses."""

from __future__ import annotations

import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from local_rag.logger import log_request_id

_CORRELATION_HEADER = "X-Correlation-ID"


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        correlation_id = request.headers.get(_CORRELATION_HEADER) or str(uuid.uuid4())[:12]
        request.state.correlation_id = correlation_id
        token = log_request_id.set(correlation_id)
        try:
            response = await call_next(request)
        finally:
            log_request_id.reset(token)
        response.headers.setdefault(_CORRELATION_HEADER, correlation_id)
        return response
