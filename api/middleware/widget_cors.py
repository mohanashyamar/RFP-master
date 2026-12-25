"""Path-scoped CORS for embeddable widget endpoints (/v1/* and /widget/*).

Configured via ``WIDGET_CORS_ALLOWED_ORIGINS`` (comma-separated origins, or ``*``).
Only widget paths receive these headers, and responses never allow credentials,
so credentialed ``/api/*`` admin endpoints keep the stricter global CORS policy.
"""

from __future__ import annotations

import os

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import PlainTextResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_WIDGET_PREFIXES = ("/v1/", "/widget/")
_ALLOWED_METHODS = "GET, POST, OPTIONS"
_ALLOWED_HEADERS = "Authorization, Content-Type, X-API-Key, X-Org-Id, X-Correlation-ID"


def widget_cors_allowed_origins() -> frozenset[str]:
    raw = os.getenv("WIDGET_CORS_ALLOWED_ORIGINS", "").strip()
    return frozenset(origin.strip().rstrip("/") for origin in raw.split(",") if origin.strip())


def _is_widget_path(path: str) -> bool:
    return path.startswith(_WIDGET_PREFIXES) or path == "/v1"


def _allowed_origin(origin: str, allowed: frozenset[str]) -> str | None:
    if not origin or not allowed:
        return None
    if "*" in allowed:
        return "*"
    normalized = origin.rstrip("/")
    return normalized if normalized in allowed else None


class WidgetCorsMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not _is_widget_path(str(scope.get("path", ""))):
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        origin = headers.get("origin", "")
        allowed = _allowed_origin(origin, widget_cors_allowed_origins())
        if allowed is None:
            await self.app(scope, receive, send)
            return

        if scope["method"] == "OPTIONS" and "access-control-request-method" in headers:
            response: Response = PlainTextResponse("OK", status_code=200)
            response.headers["Access-Control-Allow-Methods"] = _ALLOWED_METHODS
            response.headers["Access-Control-Allow-Headers"] = (
                headers.get("access-control-request-headers") or _ALLOWED_HEADERS
            )
            response.headers["Access-Control-Max-Age"] = "600"
            _apply_cors_headers(response.headers, allowed)
            await response(scope, receive, send)
            return

        async def send_with_cors(message: Message) -> None:
            if message["type"] == "http.response.start":
                mutable = MutableHeaders(scope=message)
                _apply_cors_headers(mutable, allowed)
            await send(message)

        await self.app(scope, receive, send_with_cors)


def _apply_cors_headers(headers: MutableHeaders, allowed: str) -> None:
    headers["Access-Control-Allow-Origin"] = allowed
    vary = headers.get("Vary")
    if not vary:
        headers["Vary"] = "Origin"
    elif "origin" not in {part.strip().lower() for part in vary.split(",")}:
        headers["Vary"] = f"{vary}, Origin"
    if "Access-Control-Allow-Credentials" in headers:
        del headers["Access-Control-Allow-Credentials"]
