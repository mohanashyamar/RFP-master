"""Global plugin registry for parsers, backends, rerankers."""

from __future__ import annotations

from typing import Any, Callable, TypeVar

T = TypeVar("T")

_parsers: dict[str, type] = {}
_backends: dict[str, type] = {}
_rerankers: dict[str, type] = {}
_llm_providers: dict[str, type] = {}
_formatters: dict[str, type] = {}
_enrichers: dict[str, type] = {}


def register_parser_class(*extensions: str, cls: type) -> type:
    for ext in extensions:
        key = ext if ext.startswith(".") else f".{ext}"
        _parsers[key.lower()] = cls
    return cls


def register_backend_class(name: str, cls: type) -> type:
    _backends[name.lower()] = cls
    return cls


def register_reranker_class(name: str, cls: type) -> type:
    _rerankers[name.lower()] = cls
    return cls


def register_llm_class(name: str, cls: type) -> type:
    _llm_providers[name.lower()] = cls
    return cls


def register_formatter_class(name: str, cls: type) -> type:
    _formatters[name.lower()] = cls
    return cls


def register_enricher_class(name: str, cls: type) -> type:
    _enrichers[name.lower()] = cls
    return cls


def get_parser_registry() -> dict[str, type]:
    return dict(_parsers)


def get_backend_registry() -> dict[str, type]:
    return dict(_backends)


def get_reranker_registry() -> dict[str, type]:
    return dict(_rerankers)


def get_llm_provider_registry() -> dict[str, type]:
    return dict(_llm_providers)


def get_formatter_registry() -> dict[str, type]:
    return dict(_formatters)


def get_enricher_registry() -> dict[str, type]:
    return dict(_enrichers)


def clear_registries_for_tests() -> None:
    _parsers.clear()
    _backends.clear()
    _rerankers.clear()
    _llm_providers.clear()
    _formatters.clear()
    _enrichers.clear()
