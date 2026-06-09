"""Load third-party plugins via importlib.metadata entry points."""

from __future__ import annotations

import importlib.metadata
import logging

_log = logging.getLogger(__name__)

_ENTRY_GROUPS = (
    "local_rag.parsers",
    "local_rag.backends",
    "local_rag.llm_providers",
)

_plugins_loaded = False
_builtins_registered = False


def load_plugins() -> None:
    """Register entry point classes into the in-process plugin registry."""
    global _plugins_loaded
    if _plugins_loaded:
        return
    from local_rag.plugins.registry import (
        register_backend_class,
        register_llm_class,
        register_parser_class,
    )

    for group in _ENTRY_GROUPS:
        try:
            eps = importlib.metadata.entry_points(group=group)
        except TypeError:
            eps = importlib.metadata.entry_points().get(group, ())
        for ep in eps:
            try:
                cls = ep.load()
            except Exception as exc:
                _log.warning("Failed to load entry point %s: %s", ep.name, exc)
                continue
            if group == "local_rag.parsers":
                register_parser_class(f".{ep.name}", cls=cls)
            elif group == "local_rag.backends":
                register_backend_class(ep.name, cls)
            elif group == "local_rag.llm_providers":
                register_llm_class(ep.name, cls)
    _plugins_loaded = True


def register_builtin_plugins() -> None:
    """Register built-in Chroma backend and document parsers."""
    global _builtins_registered
    if _builtins_registered:
        return
    from local_rag.ingest.parsers.builtin import register_builtin_parsers
    from local_rag.index.backend import ChromaBm25Backend
    from local_rag.plugins.registry import register_backend_class

    register_builtin_parsers()
    register_backend_class("chroma", ChromaBm25Backend)
    from local_rag.ingest.chunkers.semantic import SemanticTextChunker
    from local_rag.plugins.registry import register_chunker_class

    register_chunker_class("semantic", SemanticTextChunker)
    from local_rag.providers.llm.factory import register_builtin_llm_providers

    register_builtin_llm_providers()
    _builtins_registered = True


def reset_plugin_discovery_for_tests() -> None:
    """Allow tests to reload entry points after clearing registries."""
    global _plugins_loaded, _builtins_registered
    _plugins_loaded = False
    _builtins_registered = False
