"""MCP integration config export for Cursor and other clients."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from local_rag.org.mcp_snippet import build_cursor_mcp_config
from local_rag.security.api_key_registry import get_request_api_key_scope
from local_rag.workspace.loader import load_workspace

router = APIRouter(prefix="/api/mcp", tags=["mcp"])


def _allowed_org_ids_for_caller() -> frozenset[str] | None:
    scope = get_request_api_key_scope()
    if scope is None or "*" in scope:
        return None
    return scope


@router.get("/cursor-config")
async def cursor_mcp_config() -> dict[str, Any]:
    """Cursor mcpServers block scoped to organizations the caller may access."""
    allowed = _allowed_org_ids_for_caller()
    if allowed is not None:
        manifest = load_workspace(create_if_missing=False)
        if manifest is not None:
            allowed = frozenset(
                oid for oid in allowed if manifest.organization_by_id(oid) is not None
            )
    return build_cursor_mcp_config(allowed_org_ids=allowed)
