"""Domain 4: workspace isolation, plugins, observability (parts A–E)."""

from __future__ import annotations

from pathlib import Path

import pytest

from local_rag.health import probe_health
from local_rag.org.isolation import OrgIsolationError, assert_parent_in_org
from local_rag.plugins.discovery import (
    load_plugins,
    register_builtin_plugins,
    reset_plugin_discovery_for_tests,
)
from local_rag.plugins.registry import clear_registries_for_tests, get_parser_registry
from local_rag.workspace.operations import add_node, move_node
from local_rag.workspace.org import create_organization
from local_rag.workspace.schema import NODE_TEAM


def test_load_plugins_is_idempotent() -> None:
    clear_registries_for_tests()
    reset_plugin_discovery_for_tests()
    register_builtin_plugins()
    load_plugins()
    count_after_first = len(get_parser_registry())
    load_plugins()
    assert len(get_parser_registry()) == count_after_first


def test_assert_parent_in_org_requires_active_org(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    from local_rag.org.context import set_active_org_id
    from local_rag.workspace.loader import clear_workspace_cache

    clear_workspace_cache()
    set_active_org_id(None)
    with pytest.raises(OrgIsolationError):
        assert_parent_in_org("any-parent", None)


def test_move_node_cross_org_raises_org_isolation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    projects = tmp_path / "projects"
    projects.mkdir()
    ws = projects / "_workspace"
    ws.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: ws)
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    from local_rag.workspace.loader import clear_workspace_cache, workspace_path

    if workspace_path().is_file():
        workspace_path().unlink()
    clear_workspace_cache()
    _, _, root_a = create_organization(display_name="Org A", org_id="org-a")
    _, _, root_b = create_organization(display_name="Org B", org_id="org-b")
    team = add_node(node_type=NODE_TEAM, display_name="T1", parent_id=root_a.id)[1]
    with pytest.raises(OrgIsolationError, match="organization boundaries"):
        move_node(team.id, parent_id=root_b.id)


def test_probe_health_without_context() -> None:
    health = probe_health(None, use_active_context=False)
    assert health.started is False
    assert health.vector_store is False
