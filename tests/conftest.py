"""Shared pytest fixtures."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _reset_rag_config_state() -> None:
    """Prevent cross-test leakage of active RAGConfig / manifest overlays."""
    yield
    import warnings
    from local_rag.config import reload_runtime_config, set_active_manifest
    from local_rag.core.config_builder import clear_active_rag_config

    clear_active_rag_config()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        set_active_manifest(None)
    reload_runtime_config()
