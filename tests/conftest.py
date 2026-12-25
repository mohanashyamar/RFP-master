"""Shared pytest fixtures."""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest

pytest_plugins = ["tests.fixtures.workspace"]

_ORG_CLEANUP_IDS: list[str] = []


def register_org_for_cleanup(org_id: str) -> None:
    if org_id and org_id not in _ORG_CLEANUP_IDS:
        _ORG_CLEANUP_IDS.append(org_id)


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "chroma: tests that require a live Chroma HTTP server (CHROMA_HOST set)",
    )


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    if not _ORG_CLEANUP_IDS:
        return
    from local_rag.workspace.org import delete_organization

    for org_id in _ORG_CLEANUP_IDS:
        try:
            delete_organization(org_id, hard_projects=True)
        except ValueError:
            pass
        if os.getenv("CHROMA_HOST", "").strip():
            from local_rag.vectorstore.chroma_client import purge_org_chroma

            purge_org_chroma(org_id)
    _ORG_CLEANUP_IDS.clear()


@pytest.fixture
def chroma_http_required() -> None:
    if not os.getenv("CHROMA_HOST", "").strip():
        pytest.skip("CHROMA_HOST not set — start RaaS stack (make dev) for Chroma HTTP tests")


@pytest.fixture
def isolated_projects(tmp_path, monkeypatch):
    """Temporary projects root shared by project loader tests."""
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    return projects


@pytest.fixture(autouse=True)
def _restore_process_environ() -> Iterator[None]:
    """Undo direct ``os.environ`` writes (e.g. project activation) so they never leak into later tests."""
    snapshot = dict(os.environ)
    yield
    for key in os.environ.keys() - snapshot.keys():
        del os.environ[key]
    for key, value in snapshot.items():
        if os.environ.get(key) != value:
            os.environ[key] = value


@pytest.fixture(autouse=True)
def _local_dev_deploy_profile(monkeypatch):
    """Allow API routes without SMARTD_API_KEY in unit tests."""
    from local_rag.runtime.security_flags import reset_runtime_security_flags_for_tests

    monkeypatch.setenv("SMARTD_DEPLOY_PROFILE", "dev-docker")
    monkeypatch.setenv("AUTH_BREACHED_PASSWORD_CHECK_ENABLED", "false")
    # A developer shell may export PROJECT_STORE=postgres. Unit tests that
    # isolate workspace.yaml must not read or overwrite that shared store.
    # Tests that need Postgres set PROJECT_STORE again in their own fixture.
    monkeypatch.setenv("PROJECT_STORE", "yaml")
    reset_runtime_security_flags_for_tests()


@pytest.fixture(autouse=True)
def _restore_plugin_registries() -> Iterator[None]:
    """Tests that clear plugin registries must not leak an empty registry."""
    yield
    from local_rag.ingest.parsers.builtin import register_builtin_parsers
    from local_rag.plugins.discovery import register_builtin_plugins, reset_plugin_discovery_for_tests
    from local_rag.plugins.registry import clear_registries_for_tests

    clear_registries_for_tests()
    reset_plugin_discovery_for_tests()
    register_builtin_parsers()
    register_builtin_plugins()


@pytest.fixture(autouse=True)
def _reset_rag_config_state() -> Iterator[None]:
    """Prevent cross-test leakage of active RAGConfig / manifest overlays."""
    yield
    import warnings
    from local_rag.config import reload_runtime_config, set_active_manifest
    from local_rag.core.config_builder import clear_active_rag_config

    clear_active_rag_config()
    from local_rag.org.context import set_active_org_id
    from local_rag.workspace.loader import clear_workspace_cache

    set_active_org_id(None)
    clear_workspace_cache()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        set_active_manifest(None)
    try:
        from local_rag.db.postgres import close_postgres_pool

        close_postgres_pool()
        reload_runtime_config()
    except Exception as exc:
        pytest.fail(f"Test isolation cleanup failed: {exc}")
