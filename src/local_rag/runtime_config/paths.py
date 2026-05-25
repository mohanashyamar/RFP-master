"""Lazy path resolution from active RAGConfig (reload-safe)."""

from __future__ import annotations

from pathlib import Path

from local_rag.core.config_builder import get_active_rag_config
from local_rag.core.rag_config import RAGConfig


def active_rag_config() -> RAGConfig:
    return get_active_rag_config()


def active_project_root() -> Path:
    return active_rag_config().storage.project_root


def active_log_dir() -> Path:
    return active_rag_config().storage.log_dir
