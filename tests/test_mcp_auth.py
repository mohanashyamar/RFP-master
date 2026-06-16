"""MCP gateway JWT and API key authentication."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from local_rag.security.jwt_auth import create_access_token
from local_rag.security.user_scope_cache import UserScopeSnapshot
from local_rag.workspace.org import create_organization
from services.mcp_gateway.auth import McpAuthMiddleware


def _client() -> TestClient:
    async def ok(_request: Request) -> PlainTextResponse:
        return PlainTextResponse("ok")

    app = Starlette(routes=[Route("/mcp", ok)])
    app.add_middleware(McpAuthMiddleware)
    return TestClient(app)


@pytest.fixture
def mcp_auth_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JWT_SECRET_KEY", "j" * 32)
    monkeypatch.setenv(
        "SMARTD_API_KEYS",
        json.dumps({"tenant-key": ["org-a"]}),
    )
    monkeypatch.delenv("SMARTD_API_KEY", raising=False)
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")


@pytest.fixture
def multi_org_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    (projects / "_workspace").mkdir(parents=True)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: projects / "_workspace")
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    from local_rag.workspace.loader import clear_workspace_cache, workspace_path

    if workspace_path().is_file():
        workspace_path().unlink()
    clear_workspace_cache()
    create_organization(display_name="A", org_id="org-a")
    create_organization(display_name="B", org_id="org-b")
    yield


def test_mcp_bearer_token_allows_request(mcp_auth_env: None) -> None:
    token, _jti = create_access_token(
        "user-1",
        token_version=1,
        is_platform_admin=False,
    )
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={"org-a": "member"},
        token_version=1,
    )
    with patch("local_rag.security.http_request_auth.load_user_scope_snapshot", return_value=snapshot):
        with patch("local_rag.security.http_request_auth.get_user_by_id", return_value=None):
            with patch("local_rag.security.user_store.get_user_by_id", return_value=None):
                response = _client().get("/mcp", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200


def test_mcp_invalid_bearer_returns_401(mcp_auth_env: None) -> None:
    response = _client().get("/mcp", headers={"Authorization": "Bearer not-valid"})
    assert response.status_code == 401


def test_mcp_api_key_allows_request(mcp_auth_env: None) -> None:
    response = _client().get("/mcp", headers={"X-API-Key": "tenant-key"})
    assert response.status_code == 200


def test_mcp_must_change_password_blocks_bearer(mcp_auth_env: None) -> None:
    token, _jti = create_access_token(
        "user-1",
        token_version=1,
        is_platform_admin=False,
    )
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={"org-a": "member"},
        token_version=1,
        must_change_password=True,
    )
    with patch("local_rag.security.http_request_auth.load_user_scope_snapshot", return_value=snapshot):
        with patch("local_rag.security.http_request_auth.get_user_by_id", return_value=None):
            with patch("local_rag.security.user_store.get_user_by_id", return_value=None):
                response = _client().get("/mcp", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403
    assert response.json().get("code") == "must_change_password"


def test_mcp_instructions_exclude_org_directory(multi_org_env) -> None:
    from services.mcp_gateway import server

    instructions = server._load_instructions()
    assert "org-b" not in instructions
    assert "WORKSPACE ORGANIZATIONS" not in instructions



