"""Org role enforcement (member / org_admin / readonly API keys)."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from api.deps.org_role import require_org_admin, require_org_member, require_org_reader, resolve_effective_org_role
from local_rag.security.api_key_registry import (
    authenticate_api_key_with_registry,
    bind_request_api_key_org_roles,
    bind_request_api_key_scope,
)
from local_rag.security.org_roles import USER_ORG_ROLE_ADMIN, USER_ORG_ROLE_MEMBER
from local_rag.security.request_principal import RequestPrincipal, bind_request_principal, reset_request_principal
from local_rag.security.user_scope_cache import UserScopeSnapshot


def _bind_api_key(scope: frozenset[str], roles: dict[str, str] | None = None) -> None:
    bind_request_api_key_scope(scope)
    bind_request_api_key_org_roles(roles)


def test_resolve_effective_org_role_for_jwt_member() -> None:
    principal = RequestPrincipal(user_id="user-1", is_platform_admin=False, email="u@example.com")
    token = bind_request_principal(principal)
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={"org-a": USER_ORG_ROLE_MEMBER},
        token_version=1,
    )
    _bind_api_key(frozenset({"org-a"}))
    try:
        with patch("api.deps.org_role.load_user_scope_snapshot", return_value=snapshot):
            assert resolve_effective_org_role("org-a") == USER_ORG_ROLE_MEMBER
            require_org_member("org-a")
            require_org_reader("org-a")
            with pytest.raises(HTTPException) as exc:
                require_org_admin("org-a")
            assert exc.value.status_code == 403
    finally:
        reset_request_principal(token)
        bind_request_api_key_scope(None)
        bind_request_api_key_org_roles(None)


def test_resolve_effective_org_role_for_readonly_api_key() -> None:
    registry = {"reader-key": frozenset({"org-a"})}
    role_maps = {"reader-key": {"org-a": "readonly"}}
    auth = authenticate_api_key_with_registry("reader-key", registry=registry, role_maps=role_maps)
    assert auth is not None
    _bind_api_key(auth.org_scope, auth.org_roles)
    try:
        assert resolve_effective_org_role("org-a") == "readonly"
        require_org_reader("org-a")
        with pytest.raises(HTTPException):
            require_org_member("org-a")
    finally:
        bind_request_api_key_scope(None)
        bind_request_api_key_org_roles(None)


def test_readonly_api_key_cannot_ingest(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    from api.main import app
    from local_rag.project.loader import save_manifest
    from local_rag.project.manifest import new_project_manifest
    from local_rag.workspace.operations import add_node
    from local_rag.workspace.org import create_organization
    from local_rag.workspace.schema import NODE_COLLECTION

    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "prod-docker")
    monkeypatch.delenv("SMARTD_ALLOW_INSECURE_API", raising=False)
    monkeypatch.setenv(
        "SMARTD_API_KEYS",
        json.dumps({"reader": [{"org": "org-a", "role": "readonly"}]}),
    )
    monkeypatch.delenv("SMARTD_API_KEY", raising=False)
    from local_rag.workspace.loader import clear_workspace_cache

    clear_workspace_cache()
    save_manifest(new_project_manifest("lib-a", display_name="A"))
    _, _, root_a = create_organization(display_name="Org A", org_id="org-a")
    add_node(
        node_type=NODE_COLLECTION,
        display_name="Coll A",
        parent_id=root_a.id,
        project_id="lib-a",
    )
    client = TestClient(app)
    response = client.post(
        "/api/projects/lib-a/ingest/dry-run",
        json={"clean_first": False},
        headers={"X-API-Key": "reader", "X-Org-Id": "org-a"},
    )
    assert response.status_code == 403


def test_org_admin_snapshot_can_manage_structure_role_gate() -> None:
    principal = RequestPrincipal(user_id="admin-1", is_platform_admin=False, email="admin@org.local")
    token = bind_request_principal(principal)
    snapshot = UserScopeSnapshot(
        is_active=True,
        is_platform_admin=False,
        org_roles={"org-a": USER_ORG_ROLE_ADMIN},
        token_version=1,
    )
    _bind_api_key(frozenset({"org-a"}))
    try:
        with patch("api.deps.org_role.load_user_scope_snapshot", return_value=snapshot):
            require_org_admin("org-a")
            require_org_member("org-a")
    finally:
        reset_request_principal(token)
        bind_request_api_key_scope(None)
        bind_request_api_key_org_roles(None)
