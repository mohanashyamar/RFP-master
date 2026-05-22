"""Decorator-based plugin registration."""

from __future__ import annotations

from local_rag.plugins.registry import (
    register_backend_class,
    register_enricher_class,
    register_formatter_class,
    register_llm_class,
    register_parser_class,
    register_reranker_class,
)


def register_parser(*extensions: str):
    def decorator(cls: type) -> type:
        return register_parser_class(*extensions, cls=cls)
    return decorator


def register_backend(name: str):
    def decorator(cls: type) -> type:
        return register_backend_class(name, cls)
    return decorator


def register_reranker(name: str):
    def decorator(cls: type) -> type:
        return register_reranker_class(name, cls)
    return decorator


def register_llm_provider(name: str):
    def decorator(cls: type) -> type:
        return register_llm_class(name, cls)
    return decorator


def register_formatter(name: str):
    def decorator(cls: type) -> type:
        return register_formatter_class(name, cls)
    return decorator


def register_enricher(name: str | None = None):
    def decorator(cls: type) -> type:
        key = name or cls.__name__
        return register_enricher_class(key, cls)
    return decorator
