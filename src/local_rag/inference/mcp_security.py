"""
MCP production path guards — retrieval is always local (on-device or model-server).
"""

from __future__ import annotations


def mcp_require_local_inference_enabled() -> bool:
    from local_rag.core.config_builder import resolve_config_attr

    return bool(resolve_config_attr("MCP_REQUIRE_LOCAL_INFERENCE"))


def assert_mcp_local_inference_stack() -> None:
    """No-op: retained for MCP gateway startup and tests."""
    return None
