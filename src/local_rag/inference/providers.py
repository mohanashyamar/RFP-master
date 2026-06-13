"""Normalize manifest inference provider values."""

from __future__ import annotations

from local_rag.providers.inference_backend import normalize_inference_backend

_MODEL_SERVER = "model_server"
_JINA_CLOUD = "jina_cloud"
_COHERE_CLOUD = "cohere_cloud"


def normalize_inference_provider(value: str | None) -> str:
    """Map manifest/env provider strings to a supported inference backend id."""
    backend = normalize_inference_backend(value)
    if backend == _JINA_CLOUD:
        return _JINA_CLOUD
    if backend == _COHERE_CLOUD:
        return _COHERE_CLOUD
    return _MODEL_SERVER
