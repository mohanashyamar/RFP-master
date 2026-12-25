"""Per-organization Cursor MCP config and X-Org-Id default org."""

from __future__ import annotations

from pathlib import Path

import pytest
from starlette.testclient import TestClient

from local_rag.org.mcp_default_org import reset_default_mcp_org_id, set_default_mcp_org_id
from local_rag.org.mcp_snippet import (
    build_cursor_mcp_config,
    build_org_mcp_snippet,
    mcp_server_display_key,
)
from local_rag.org.request_scope import resolve_effective_org_id
from local_rag.workspace.org import create_organization


@pytest.fixture()
def workspace_orgs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: projects / "_workspace")
    from local_rag.workspace.loader import workspace_path

    if workspace_path().is_file():
        workspace_path().unlink()
    create_organization(display_name="Acme Corp", org_id="acme")
    create_organization(display_name="Beta LLC", org_id="beta")


def test_mcp_server_display_key_unique_on_duplicate_names(
    workspace_orgs: None,
) -> None:
    from local_rag.workspace.loader import workspace_path

    if workspace_path().is_file():
        workspace_path().unlink()
    create_organization(display_name="Same Name", org_id="org-a")
    create_organization(display_name="Same Name", org_id="org-b")
    key_a = mcp_server_display_key("Same Name", "org-a")
    key_b = mcp_server_display_key("Same Name", "org-b")
    assert key_a != key_b
    assert "org-a" in key_a or "org-b" in key_b


def test_build_cursor_mcp_config_one_entry_per_org(workspace_orgs: None) -> None:
    config = build_cursor_mcp_config()
    servers = config["mcpServers"]
    assert len(servers) == 2
    for key, block in servers.items():
        assert key.startswith("Nexus RAG Platform — ")
        assert block["url"].endswith("/mcp")
        assert block["headers"]["X-Org-Id"] in {"acme", "beta"}


def test_build_org_mcp_snippet_includes_org_header(workspace_orgs: None) -> None:
    snippet = build_org_mcp_snippet("acme", display_name="Acme Corp")
    assert snippet["mcp_server_key"] == "Nexus RAG Platform — Acme Corp"
    servers = snippet["mcpServers"]
    assert len(servers) == 1
    block = next(iter(servers.values()))
    assert block["headers"]["X-Org-Id"] == "acme"


def test_connection_details_includes_mcp_server_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: projects / "_workspace")
    from local_rag.workspace.loader import workspace_path

    if workspace_path().is_file():
        workspace_path().unlink()
    create_organization(display_name="Test Org 1", org_id="test-org-1")
    from api.main import app

    client = TestClient(app)
    response = client.get("/api/organizations/test-org-1/connection-details")
    assert response.status_code == 200
    body = response.json()
    assert body["mcp_server_key"] == "Nexus RAG Platform — Test Org 1"
    servers = body["mcp_snippet"]["mcpServers"]
    assert "Nexus RAG Platform — Test Org 1" in servers
    assert servers["Nexus RAG Platform — Test Org 1"]["headers"]["X-Org-Id"] == "test-org-1"


def test_cursor_config_api(workspace_orgs: None) -> None:
    from api.main import app

    client = TestClient(app)
    response = client.get("/api/mcp/cursor-config")
    assert response.status_code == 200
    servers = response.json()["mcpServers"]
    assert len(servers) == 2


def test_cursor_config_api_scoped_to_caller_org(
    workspace_orgs: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json

    from api.main import app

    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")
    monkeypatch.delenv("SMARTD_ALLOW_INSECURE_API", raising=False)
    monkeypatch.setenv(
        "SMARTD_API_KEYS",
        json.dumps({"key-acme": ["acme"]}),
    )
    monkeypatch.delenv("SMARTD_API_KEY", raising=False)
    client = TestClient(app)
    response = client.get("/api/mcp/cursor-config", headers={"X-API-Key": "key-acme"})
    assert response.status_code == 200
    servers = response.json()["mcpServers"]
    assert len(servers) == 1
    for block in servers.values():
        assert block["headers"]["X-Org-Id"] == "acme"


def test_resolve_effective_org_id_prefers_argument(workspace_orgs: None) -> None:
    token = set_default_mcp_org_id("acme")
    try:
        assert resolve_effective_org_id("beta") == "beta"
        assert resolve_effective_org_id("") == "acme"
        assert resolve_effective_org_id(None) == "acme"
    finally:
        reset_default_mcp_org_id(token)


def test_resolve_effective_org_id_requires_value(workspace_orgs: None) -> None:
    with pytest.raises(ValueError, match="org_id is required"):
        resolve_effective_org_id("")


def test_mcp_org_header_middleware_rejects_unknown_org(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SMARTD_API_KEYS", "")
    monkeypatch.delenv("SMARTD_API_KEY", raising=False)
    from services.mcp_gateway.org_header import McpOrgHeaderMiddleware
    from starlette.applications import Starlette
    from starlette.responses import PlainTextResponse
    from starlette.routing import Route

    def ok(_request):
        return PlainTextResponse("ok")

    app = Starlette(routes=[Route("/", ok)])
    app.add_middleware(McpOrgHeaderMiddleware)
    client = TestClient(app)
    response = client.get("/", headers={"X-Org-Id": "nonexistent-org"})
    assert response.status_code == 403
