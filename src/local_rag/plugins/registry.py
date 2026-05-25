"""Global plugin registry for parsers, backends, rerankers."""

from __future__ import annotations

import threading
from typing import Any, Callable, TypeVar

T = TypeVar("T")

_registry_lock = threading.RLock()
_parsers: dict[str, type] = {}
_backends: dict[str, type] = {}
_rerankers: dict[str, type] = {}
_llm_providers: dict[str, type] = {}
_formatters: dict[str, type] = {}
_enrichers: dict[str, type] = {}


def register_parser_class(*extensions: str, cls: type) -> type:
    with _registry_lock:
        for ext in extensions:
            key = ext if ext.startswith(".") else f".{ext}"
            _parsers[key.lower()] = cls
    return cls


def register_backend_class(name: str, cls: type) -> type:
    with _registry_lock:
        _backends[name.lower()] = cls
    return cls


def register_reranker_class(name: str, cls: type) -> type:
    with _registry_lock:
        _rerankers[name.lower()] = cls
    return cls


def register_llm_class(name: str, cls: type) -> type:
    with _registry_lock:
        _llm_providers[name.lower()] = cls
    return cls


def register_formatter_class(name: str, cls: type) -> type:
    with _registry_lock:
        _formatters[name.lower()] = cls
    return cls


def register_enricher_class(name: str, cls: type) -> type:
    with _registry_lock:
        _enrichers[name.lower()] = cls
    return cls


def get_parser_registry() -> dict[str, type]:
    with _registry_lock:
        return dict(_parsers)


def get_backend_registry() -> dict[str, type]:
    with _registry_lock:
        return dict(_backends)


def get_reranker_registry() -> dict[str, type]:
    with _registry_lock:
        return dict(_rerankers)


def get_llm_provider_registry() -> dict[str, type]:
    with _registry_lock:
        return dict(_llm_providers)


def get_formatter_registry() -> dict[str, type]:
    with _registry_lock:
        return dict(_formatters)


def get_enricher_registry() -> dict[str, type]:
    with _registry_lock:
        return dict(_enrichers)


def clear_registries_for_tests() -> None:
    with _registry_lock:
        _parsers.clear()
        _backends.clear()
        _rerankers.clear()
        _llm_providers.clear()
        _formatters.clear()
        _enrichers.clear()
