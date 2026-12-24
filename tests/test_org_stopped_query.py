"""Stopped organizations must not be queryable via MCP lazy-warm or scoped search."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from local_rag.org_registry import get_org_registry
from local_rag.project.loader import save_manifest
from local_rag.project.manifest import new_project_manifest
from local_rag.workspace.operations import add_node
from local_rag.workspace.org import create_organization
from local_rag.workspace.schema import NODE_COLLECTION


@pytest.fixture
def stopped_org_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: projects / "_workspace")
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    import local_rag.org_registry as org_reg_mod
    import local_rag.project_registry as proj_reg_mod

    org_reg_mod._org_registry = None
    proj_reg_mod._registry = None
    from local_rag.workspace.loader import clear_workspace_cache, workspace_path

    if workspace_path().is_file():
        workspace_path().unlink()
    clear_workspace_cache()
    org_id = "rfp"
    save_manifest(new_project_manifest("lib-one", org_id=org_id))
    _, _, root = create_organization(display_name="RFP", org_id=org_id)
    add_node(
        node_type=NODE_COLLECTION,
        display_name="C1",
        parent_id=root.id,
        project_id="lib-one",
    )
    yield org_id


def test_stop_org_marks_stopped_and_skips_lazy_warm(stopped_org_env: str) -> None:
    from local_rag.org.request_scope import assert_org_query_allowed, ensure_org_warmed

    org_id = stopped_org_env
    registry = get_org_registry()
    with patch("local_rag.index.registry.get_index_backend") as get_backend:
        get_backend.return_value.load.return_value = True
        get_backend.return_value.is_ready.return_value = True
        registry.start_org(org_id)
    registry.stop_org(org_id)
    assert registry.is_org_stopped(org_id)
    assert not registry.is_org_running(org_id)
    with pytest.raises(ValueError, match="stopped"):
        assert_org_query_allowed(org_id)
    ensure_org_warmed(org_id)
    assert not registry.is_org_running(org_id)


def test_start_org_clears_stopped_flag(stopped_org_env: str) -> None:
    org_id = stopped_org_env
    registry = get_org_registry()
    registry.stop_org(org_id)
    assert registry.is_org_stopped(org_id)
    with patch("local_rag.index.registry.get_index_backend") as get_backend:
        get_backend.return_value.load.return_value = True
        get_backend.return_value.is_ready.return_value = True
        registry.start_org(org_id)
    assert not registry.is_org_stopped(org_id)


def test_scoped_search_returns_org_stopped(stopped_org_env: str) -> None:
    from local_rag.org.request_scope import resolve_org_scope
    from local_rag.workspace.scoped_search import execute_scoped_search

    org_id = stopped_org_env
    get_org_registry().stop_org(org_id)
    scope = resolve_org_scope(org_id, None)
    outcome = execute_scoped_search(
        scope.project_ids,
        query="vpn policy",
        max_results=5,
        scope_node_id=scope.scope_node_id,
    )
    assert outcome.status == "org_stopped"
    assert "stopped" in outcome.message.lower()


def test_mcp_search_reports_org_stopped(stopped_org_env: str) -> None:
    from services.mcp_gateway import server

    from local_rag.security.api_key_registry import bind_request_api_key_org_roles, bind_request_api_key_scope

    org_id = stopped_org_env
    bind_request_api_key_scope(frozenset({org_id}))
    bind_request_api_key_org_roles({org_id: "member"})
    get_org_registry().stop_org(org_id)
    server._startup_done.set()
    result = server.search_org_knowledge(org_id, "vpn policy")
    assert "[ORG_STOPPED]" in result
    assert "dashboard" in result.lower()


def test_mcp_status_reports_org_stopped(stopped_org_env: str) -> None:
    from services.mcp_gateway import server

    from local_rag.security.api_key_registry import bind_request_api_key_org_roles, bind_request_api_key_scope

    org_id = stopped_org_env
    bind_request_api_key_scope(frozenset({org_id}))
    bind_request_api_key_org_roles({org_id: "member"})
    get_org_registry().stop_org(org_id)
    server._startup_done.set()
    result = server.get_org_knowledge_base_status(org_id)
    assert "[ORG_STOPPED]" in result
