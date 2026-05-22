"""Plugin discovery and registration."""

from local_rag.plugins.decorators import (
    register_backend,
    register_enricher,
    register_formatter,
    register_llm_provider,
    register_parser,
    register_reranker,
)
from local_rag.plugins.discovery import load_plugins, register_builtin_plugins

__all__ = [
    "load_plugins",
    "register_backend",
    "register_builtin_plugins",
    "register_enricher",
    "register_formatter",
    "register_llm_provider",
    "register_parser",
    "register_reranker",
]
