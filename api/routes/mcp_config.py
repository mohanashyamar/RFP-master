"""MCP integration config export for Cursor and other clients."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from local_rag.org.mcp_snippet import build_cursor_mcp_config

router = APIRouter(prefix="/api/mcp", tags=["mcp"])


@router.get("/cursor-config")
async def cursor_mcp_config() -> dict[str, Any]:
    """Cursor mcpServers block with one HTTP entry per workspace organization."""
    return build_cursor_mcp_config()
