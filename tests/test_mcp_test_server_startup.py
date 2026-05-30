"""Deprecated apps/test MCP stub exits with guidance."""

from __future__ import annotations

from pathlib import Path


def test_apps_test_mcp_server_is_deprecated_stub() -> None:
    path = Path(__file__).resolve().parent.parent / "apps" / "test" / "mcp_server.py"
    text = path.read_text(encoding="utf-8")
    assert "stdio MCP" in text or "deprecated" in text.lower()
    assert "sys.exit(1)" in text
