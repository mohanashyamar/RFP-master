"""MCP Phase 6 hardening: platform-scoped API key restrictions."""

from __future__ import annotations

import asyncio

import pytest

from local_rag.security.api_key_registry import bind_request_api_key_org_roles, bind_request_api_key_scope


async def _call_tool(name: str, arguments: dict | None = None) -> str:
    from services.mcp_gateway import server

    result = await server.mcp.call_tool(name, arguments or {})
    blocks, meta = result
    if meta and "result" in meta:
        return str(meta["result"])
    if blocks:
        return str(blocks[0].text)
    return ""


@pytest.fixture(autouse=True)
def _reset_auth():
    yield
    bind_request_api_key_scope(None)
    bind_request_api_key_org_roles(None)


def test_platform_scoped_api_key_blocked_on_org_tool() -> None:
    from services.mcp_gateway import server

    server._startup_done.set()
    bind_request_api_key_scope(frozenset({"*"}))
    bind_request_api_key_org_roles({})
    out = asyncio.run(_call_tool("get_org_webhook", {"org_id": "org-a"}))
    assert "[FORBIDDEN]" in out
    assert "Org-scoped API key" in out


def test_org_scoped_api_key_allowed_on_org_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    from services.mcp_gateway import server

    server._startup_done.set()
    bind_request_api_key_scope(frozenset({"org-a"}))
    bind_request_api_key_org_roles({"org-a": "member"})
    monkeypatch.setattr(
        "api.services.org_webhook_config_service.get_org_webhook",
        lambda _oid: {"org_id": "org-a", "enabled": False},
    )
    monkeypatch.setattr(
        "services.mcp_gateway.tools.webhooks.require_postgres",
        lambda: None,
    )
    out = asyncio.run(_call_tool("get_org_webhook", {"org_id": "org-a"}))
    assert "[FORBIDDEN] Org-scoped API key" not in out
    assert "enabled" in out
