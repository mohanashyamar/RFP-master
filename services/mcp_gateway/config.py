"""MCP gateway transport and bind configuration."""

from __future__ import annotations

import os
import sys

_ALLOWED_TRANSPORT = frozenset({"streamable-http"})


def require_streamable_http_transport() -> None:
    transport = (os.getenv("MCP_TRANSPORT") or "streamable-http").strip().lower()
    if transport not in _ALLOWED_TRANSPORT:
        print(
            f"MCP_TRANSPORT={transport!r} is not supported. "
            "Only streamable-http is allowed (stdio and sse are removed).",
            file=sys.stderr,
        )
        sys.exit(1)


def mcp_host() -> str:
    return (os.getenv("MCP_HOST") or "127.0.0.1").strip()


def mcp_port() -> int:
    return int((os.getenv("MCP_PORT") or "8081").strip())
