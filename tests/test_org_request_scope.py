"""org_request_scope kernel helper."""

from __future__ import annotations

from pathlib import Path

from unittest.mock import MagicMock

import pytest

from local_rag.workspace.org import create_organization


@pytest.fixture
def scope_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    projects = tmp_path / "projects"
    (projects / "_workspace").mkdir(parents=True)
    monkeypatch.setattr("local_rag.workspace.loader.workspace_root", lambda: projects / "_workspace")
    monkeypatch.setattr("local_rag.config.PROJECT_ROOT", tmp_path)
    from local_rag.workspace.loader import clear_workspace_cache, workspace_path

    if workspace_path().is_file():
        workspace_path().unlink()
    clear_workspace_cache()
    create_organization(display_name="Test", org_id="test-org")
    yield


def test_resolve_org_scope_root(scope_env) -> None:
    from local_rag.org.request_scope import resolve_org_scope

    scope = resolve_org_scope("test-org", None)
    assert scope.org_id == "test-org"
    assert scope.scope_node_id


def test_ensure_org_warmed_calls_registry(scope_env, monkeypatch: pytest.MonkeyPatch) -> None:
    from local_rag.org.request_scope import ensure_org_warmed

    mock_registry = MagicMock()
    mock_registry.is_org_stopped.return_value = False
    mock_registry.is_org_running.return_value = False
    mock_registry.start_org.return_value = None
    monkeypatch.setattr("local_rag.org.request_scope.get_org_registry", lambda: mock_registry)
    ensure_org_warmed("test-org")
    mock_registry.start_org.assert_called_once_with("test-org")


def test_org_request_scope_restores_nested_context(scope_env) -> None:
    from local_rag.org.context import get_active_org_id, set_active_org_id
    from local_rag.org.request_scope import org_request_scope

    token = set_active_org_id("base-org")
    try:
        with org_request_scope("test-org", warm=False):
            assert get_active_org_id() == "test-org"
            with org_request_scope("test-org", warm=False):
                assert get_active_org_id() == "test-org"
            assert get_active_org_id() == "test-org"
        assert get_active_org_id() == "base-org"
    finally:
        from local_rag.org.context import reset_active_org_id

        reset_active_org_id(token)


def test_org_request_scope_restores_on_exception(scope_env) -> None:
    from local_rag.org.context import get_active_org_id, set_active_org_id
    from local_rag.org.request_scope import org_request_scope

    token = set_active_org_id("base-org")
    try:
        with pytest.raises(RuntimeError):
            with org_request_scope("test-org", warm=False):
                assert get_active_org_id() == "test-org"
                raise RuntimeError("boom")
        assert get_active_org_id() == "base-org"
    finally:
        from local_rag.org.context import reset_active_org_id

        reset_active_org_id(token)
