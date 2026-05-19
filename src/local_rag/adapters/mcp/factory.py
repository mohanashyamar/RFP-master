"""FastMCP factory for product teams."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from mcp.server.fastmcp import FastMCP

from local_rag.engine import RetrievalEngine


def create_mcp_server(
    name: str,
    *,
    instructions: str,
    tools: list[Callable[..., Any]] | None = None,
    engine: RetrievalEngine | None = None,
) -> FastMCP:
    """
    Build a FastMCP server with shared bootstrap hooks.

    Product apps register tool callables and pass domain instructions.
    """
    mcp = FastMCP(name, instructions=instructions)
    if tools:
        for tool_fn in tools:
            mcp.tool()(tool_fn)
    if engine is not None:
        mcp._local_rag_engine = engine  # type: ignore[attr-defined]
    return mcp
