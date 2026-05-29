"""Default org_id from X-Org-Id on MCP HTTP connections (request-scoped)."""

from __future__ import annotations

from contextvars import ContextVar, Token

_default_mcp_org_id: ContextVar[str | None] = ContextVar("default_mcp_org_id", default=None)


def get_default_mcp_org_id() -> str | None:
    return _default_mcp_org_id.get()


def set_default_mcp_org_id(org_id: str) -> Token[str | None]:
    return _default_mcp_org_id.set(org_id)


def reset_default_mcp_org_id(token: Token[str | None]) -> None:
    _default_mcp_org_id.reset(token)
