"""Snapshot and typed config access without ``local_rag.config`` import-time reads."""

from __future__ import annotations

from local_rag.core.config_builder import get_active_rag_config
from local_rag.core.rag_config import RAGConfig
from local_rag.runtime_config.snapshot import RuntimeSnapshot


def active_rag_config() -> RAGConfig:
    return get_active_rag_config()


def runtime_snapshot() -> RuntimeSnapshot:
    return RuntimeSnapshot.current()


def runtime_str(key: str, default: str = "") -> str:
    return runtime_snapshot().get(key, default)
