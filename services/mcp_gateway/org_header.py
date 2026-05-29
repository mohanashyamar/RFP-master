"""Default organization from X-Org-Id on MCP HTTP requests."""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from local_rag.org.mcp_default_org import reset_default_mcp_org_id, set_default_mcp_org_id
from local_rag.org.request_scope import validate_tool_org_id

_ORG_HEADER = "X-Org-Id"


class McpOrgHeaderMiddleware(BaseHTTPMiddleware):
    """Bind optional default org_id from X-Org-Id for the MCP request lifetime."""

    async def dispatch(self, request: Request, call_next):
        org_header = (
            str(request.headers.get(_ORG_HEADER) or "").strip()
            or str(request.query_params.get("org_id") or "").strip()
        )
        token = None
        if org_header:
            try:
                validate_tool_org_id(org_header)
            except ValueError as exc:
                return JSONResponse(status_code=403, content={"detail": str(exc)})
            token = set_default_mcp_org_id(org_header)
        try:
            return await call_next(request)
        finally:
            if token is not None:
                reset_default_mcp_org_id(token)
