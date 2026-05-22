"""Embedding model resolution (provider + local path)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from local_rag.models.paths import resolve_model_reference


def resolve_embedding_provider(manifest: dict[str, Any]) -> str:
    embedding = manifest.get("embedding") or {}
    return str(embedding.get("provider", "local"))


def resolve_model_path(model_ref: str) -> Path | None:
    """Resolve ``EMBEDDING_MODEL`` / ``RERANKER_MODEL`` to a local directory when installed."""
    return resolve_model_reference(model_ref)


def effective_embedding_model(model_ref: str) -> str:
    """Return filesystem path when managed locally, otherwise the hub id."""
    local = resolve_model_path(model_ref)
    if local is not None:
        return str(local)
    return model_ref.strip()


def effective_reranker_model(model_ref: str) -> str:
    """Return filesystem path when reranker is installed locally, otherwise the hub id."""
    return effective_embedding_model(model_ref)
