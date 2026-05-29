"""Shared pytest fixtures."""

from __future__ import annotations

import importlib
from collections.abc import Iterator

import pytest


@pytest.fixture
def isolated_projects(tmp_path, monkeypatch):
    """Temporary projects root shared by project loader tests."""
    projects = tmp_path / "projects"
    projects.mkdir()
    monkeypatch.setattr("local_rag.project.loader.projects_root", lambda: projects)
    return projects


@pytest.fixture(autouse=True)
def _local_rag_dev_mode(monkeypatch):
    """Allow API routes without SMARTD_API_KEY in unit tests."""
    monkeypatch.setenv("LOCAL_RAG_DEV_MODE", "1")


@pytest.fixture(autouse=True)
def _register_rfp_synonyms() -> Iterator[None]:
    importlib.import_module("apps.rfp")
    yield


@pytest.fixture(autouse=True)
def _reset_rag_config_state() -> Iterator[None]:
    """Prevent cross-test leakage of active RAGConfig / manifest overlays."""
    yield
    import warnings
    from local_rag.config import reload_runtime_config, set_active_manifest
    from local_rag.core.config_builder import clear_active_rag_config

    clear_active_rag_config()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        set_active_manifest(None)
    try:
        reload_runtime_config()
    except Exception as exc:
        pytest.fail(f"Test isolation cleanup failed: {exc}")
