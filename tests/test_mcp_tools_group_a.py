"""Tests for Phase 5A MCP admin tools."""

from __future__ import annotations

import asyncio
from unittest.mock import patch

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
def _bind_admin_auth():
    bind_request_api_key_scope(frozenset({"org-a"}))
    bind_request_api_key_org_roles({})
    yield
    bind_request_api_key_scope(None)
    bind_request_api_key_org_roles(None)


@pytest.fixture
def gateway_ready(monkeypatch: pytest.MonkeyPatch):
    from services.mcp_gateway import server

    server._startup_done.set()
    return server


def test_list_org_members_returns_json(gateway_ready, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("services.mcp_gateway.tools.members.assert_mcp_org_members_admin", lambda _oid: None)
    monkeypatch.setattr(
        "local_rag.security.user_store.list_org_members",
        lambda _oid: [{"user_id": "u1", "email": "a@b.com", "role": "member"}],
    )
    with patch("services.mcp_gateway.tools.members.require_postgres", return_value=None):
        out = asyncio.run(_call_tool("list_org_members", {"org_id": "org-a"}))
    assert "a@b.com" in out
    assert "member" in out


def test_get_org_security_policy_delegates(gateway_ready, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "api.services.org_security_config_service.get_org_security",
        lambda _oid: {"org_id": "org-a", "mfa_required": True},
    )
    with patch("services.mcp_gateway.tools.security_sso.require_postgres", return_value=None):
        out = asyncio.run(_call_tool("get_org_security_policy", {"org_id": "org-a"}))
    assert "mfa_required" in out


def test_list_org_api_keys_requires_admin_role(gateway_ready) -> None:
    from local_rag.security.request_principal import bind_request_principal

    bind_request_principal(None)
    bind_request_api_key_scope(frozenset({"org-a"}))
    bind_request_api_key_org_roles({"org-a": "readonly"})
    out = asyncio.run(_call_tool("list_org_api_keys", {"org_id": "org-a"}))
    assert "[FORBIDDEN]" in out


def test_list_org_vector_dbs_delegates(gateway_ready, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "api.services.vector_db_catalog_service.list_org_dbs",
        lambda _oid: {"org_id": "org-a", "connections": []},
    )
    with patch("services.mcp_gateway.tools.vector_db._require_catalog", return_value=None):
        out = asyncio.run(_call_tool("list_org_vector_dbs", {"org_id": "org-a"}))
    assert "connections" in out
