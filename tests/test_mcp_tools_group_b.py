"""Tests for Phase 5B MCP operations tools."""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock, patch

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


def test_get_ingest_status_returns_queue_metrics(gateway_ready, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("services.mcp_gateway.tools.ingest_ops.assert_mcp_org_admin", lambda _oid: None)
    monkeypatch.setattr("api.jobs.ingest_queue.count_org_active_jobs", lambda _oid: 2)
    monkeypatch.setattr("api.jobs.ingest_queue.ingest_queue_depth", lambda org_id=None: 5)
    monkeypatch.setattr("api.jobs.ingest_queue.ingest_webhook_retry_depth", lambda: 1)
    monkeypatch.setattr(
        "api.jobs.ingest_queue.list_dlq_entries",
        lambda org_id=None, limit=50: [{"job_id": "j1"}],
    )
    out = asyncio.run(_call_tool("get_ingest_status", {"org_id": "org-a"}))
    assert "active_jobs" in out
    assert "dlq_items" in out
    assert "j1" in out


def test_get_retrieval_config_delegates(gateway_ready, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "api.services.org_retrieval_config_service.get_org_retrieval_config",
        lambda _oid: {"org_id": "org-a", "values": {"top_k": "10"}},
    )
    with patch("services.mcp_gateway.tools.retrieval_config.require_postgres", return_value=None):
        out = asyncio.run(_call_tool("get_retrieval_config", {"org_id": "org-a"}))
    assert "top_k" in out


def test_list_org_models_delegates(gateway_ready, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "api.services.model_catalog_service.list_org_connectable_models",
        lambda _oid: [{"id": "m1"}],
    )
    monkeypatch.setattr(
        "api.services.model_catalog_service.list_org_connected_models",
        lambda _oid: [],
    )
    with patch("services.mcp_gateway.tools.models._require_catalog", return_value=None):
        out = asyncio.run(_call_tool("list_org_models", {"org_id": "org-a"}))
    assert "connectable" in out


def test_get_org_stats_delegates(gateway_ready, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("services.mcp_gateway.tools.org_lifecycle._org_exists", lambda _oid: True)
    monkeypatch.setattr(
        "services.mcp_gateway.tools.org_lifecycle.org_chunk_stats",
        lambda _oid: {"chunk_count": 42, "document_count": 7},
    )
    out = asyncio.run(_call_tool("get_org_stats", {"org_id": "org-a"}))
    assert "chunk_count" in out
    assert "42" in out


def test_set_org_rate_limits_requires_scoped_admin(gateway_ready) -> None:
    from local_rag.security.request_principal import bind_request_principal

    bind_request_principal(None)
    bind_request_api_key_scope(frozenset({"org-a"}))
    bind_request_api_key_org_roles({"org-a": "readonly"})
    out = asyncio.run(_call_tool("set_org_rate_limits", {"org_id": "org-a", "tier": "starter"}))
    assert "[FORBIDDEN]" in out


def test_start_org_delegates(gateway_ready, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("services.mcp_gateway.tools.org_lifecycle.assert_mcp_org_admin", lambda _oid: None)
    status = MagicMock()
    status.to_dict.return_value = {"org_id": "org-a", "state": "running"}
    registry = MagicMock()
    registry.start_org.return_value = status
    monkeypatch.setattr("services.mcp_gateway.tools.org_lifecycle._org_exists", lambda _oid: True)
    monkeypatch.setattr("services.mcp_gateway.tools.org_lifecycle.get_org_registry_service", lambda: registry)
    out = asyncio.run(_call_tool("start_org", {"org_id": "org-a"}))
    assert "running" in out
