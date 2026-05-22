"""Entry point discovery loads chroma backend."""

from __future__ import annotations

from unittest.mock import patch

from local_rag.plugins.discovery import load_plugins
from local_rag.plugins.registry import clear_registries_for_tests, get_backend_registry


def test_load_plugins_registers_chroma_entry() -> None:
    from local_rag.plugins.registry import _backends
    _backends.clear()
    fake_ep = type("EP", (), {"name": "chroma", "load": lambda self: __import__(
        "local_rag.index.backend", fromlist=["ChromaBm25Backend"]
    ).ChromaBm25Backend})()
    with patch("importlib.metadata.entry_points", return_value=(fake_ep,)):
        load_plugins()
    assert "chroma" in get_backend_registry()
