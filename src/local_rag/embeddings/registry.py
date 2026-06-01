"""Embedding model resolution."""

from __future__ import annotations

from typing import Any


def resolve_embedding_provider(manifest: dict[str, Any]) -> str:
    embedding = manifest.get("embedding") or {}
    return str(embedding.get("provider", "local"))


def effective_embedding_model(model_ref: str) -> str:
    """Return the model hub id (local file resolution removed — use model-server)."""
    return model_ref.strip()


def effective_reranker_model(model_ref: str) -> str:
    return model_ref.strip()
