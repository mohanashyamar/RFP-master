"""
Guards for the Claude Desktop MCP production path (local retrieval only).
"""

from __future__ import annotations


def mcp_require_local_inference_enabled() -> bool:
    from local_rag import config
    raw = getattr(config, "MCP_REQUIRE_LOCAL_INFERENCE", True)
    if isinstance(raw, str):
        return raw.strip().lower() in ("1", "true", "yes")
    return bool(raw)


def assert_mcp_local_inference_stack() -> None:
    """No-op: retrieval is always local (SentenceTransformer + CrossEncoder)."""
    return
