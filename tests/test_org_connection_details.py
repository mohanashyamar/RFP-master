"""Organization connection-details API."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import app
from local_rag.workspace.loader import workspace_path
from local_rag.workspace.org import create_organization

from tests.fixture_secrets import fixture_header_api_key


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: projects / "_workspace")
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    monkeypatch.setenv("SMARTD_API_KEY", fixture_header_api_key())
    monkeypatch.setenv("SMARTD_PUBLIC_MCP_URL", "http://127.0.0.1:8081/mcp")
    monkeypatch.setenv("SMARTD_PUBLIC_API_URL", "http://127.0.0.1:9000")
    if workspace_path().is_file():
        workspace_path().unlink()
    create_organization(display_name="Test Org 1", org_id="test-org-1")
    return TestClient(app)


def test_connection_details_returns_org_fields(client: TestClient) -> None:
    response = client.get(
        "/api/organizations/test-org-1/connection-details",
        headers={"X-API-Key": fixture_header_api_key()},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["org_id"] == "test-org-1"
    assert body["chroma_collection"] == "(no collections)"
    assert "vector_db" in body["vector_db_path"]
    assert body["api"]["search"] == "/api/organizations/test-org-1/search"
    assert body["mcp_url"] == "http://127.0.0.1:8081/mcp"
    assert "search_org_knowledge" in body["mcp_tool_example"]
    assert body["mcp_server_key"] == "SmartD — Test Org 1"
    assert body["mcp_snippet"]["mcpServers"][body["mcp_server_key"]]["headers"]["X-Org-Id"] == "test-org-1"
    assert "mcp_snippet_text" in body
    assert body["mcp_claude_server_key"] == "smartd-test-org-1"
    claude_block = body["mcp_claude_snippet"]["mcpServers"]["smartd-test-org-1"]
    assert claude_block["command"] == "npx"
    assert "mcp-remote" in claude_block["args"][1]
    assert "X-Org-Id:test-org-1" in claude_block["args"]
    assert "mcp_claude_snippet_text" in body
    assert "http://127.0.0.1:9000/api/organizations/test-org-1/search" in body["curl_example"]


def test_connection_details_prefers_real_request_base(monkeypatch: pytest.MonkeyPatch) -> None:
    from api.services.org_connection import _effective_api_base

    monkeypatch.setenv("SMARTD_PUBLIC_API_URL", "http://127.0.0.1:9000")
    assert _effective_api_base("https://studio.example.com") == "https://studio.example.com"
    assert _effective_api_base("http://testserver") == "http://127.0.0.1:9000"
