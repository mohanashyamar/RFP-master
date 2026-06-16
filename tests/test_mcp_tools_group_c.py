"""Tests for Phase 5C MCP operational completeness tools."""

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
def gateway_ready():
    from services.mcp_gateway import server

    server._startup_done.set()
    return server


def test_get_org_webhook_delegates(gateway_ready, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "api.services.org_webhook_config_service.get_org_webhook",
        lambda _oid: {"org_id": "org-a", "enabled": True, "webhook_url": "https://example.com/hook"},
    )
    with patch("services.mcp_gateway.tools.webhooks.require_postgres", return_value=None):
        out = asyncio.run(_call_tool("get_org_webhook", {"org_id": "org-a"}))
    assert "webhook_url" in out


def test_get_org_telemetry_delegates(gateway_ready, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "api.services.org_telemetry_config_service.get_org_telemetry",
        lambda _oid: {"org_id": "org-a", "enabled": False},
    )
    with patch("services.mcp_gateway.tools.telemetry.require_postgres", return_value=None):
        out = asyncio.run(_call_tool("get_org_telemetry", {"org_id": "org-a"}))
    assert "enabled" in out


def test_get_org_audit_retention_delegates(gateway_ready, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "api.services.org_audit_retention_service.get_audit_retention",
        lambda _oid: {"org_id": "org-a", "audit_retention_days": 90},
    )
    with patch("services.mcp_gateway.tools.audit_retention.require_postgres", return_value=None):
        out = asyncio.run(_call_tool("get_org_audit_retention", {"org_id": "org-a"}))
    assert "audit_retention_days" in out


def test_get_org_prompt_config_delegates(gateway_ready, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "api.services.org_prompt_config_service.get_org_prompt_config_payload",
        lambda _oid: {"org_id": "org-a", "configured": False, "values": {}},
    )
    with patch("services.mcp_gateway.tools.prompt_config.require_postgres", return_value=None):
        out = asyncio.run(_call_tool("get_org_prompt_config", {"org_id": "org-a"}))
    assert "configured" in out


def test_list_org_connectors_delegates(gateway_ready, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "api.services.org_connector_catalog_service.list_connectors",
        lambda _oid: {"org_id": "org-a", "connectors": []},
    )
    with patch("services.mcp_gateway.tools.connectors.require_postgres", return_value=None):
        out = asyncio.run(_call_tool("list_org_connectors", {"org_id": "org-a"}))
    assert "connectors" in out


def test_set_org_prompt_config_requires_settings_admin(gateway_ready) -> None:
    from local_rag.security.request_principal import bind_request_principal

    bind_request_principal(None)
    bind_request_api_key_scope(frozenset({"org-a"}))
    bind_request_api_key_org_roles({"org-a": "readonly"})
    with patch("services.mcp_gateway.tools.prompt_config.require_postgres", return_value=None):
        out = asyncio.run(
            _call_tool("set_org_prompt_config", {"org_id": "org-a", "mcp_instructions": "test"})
        )
    assert "[FORBIDDEN]" in out
