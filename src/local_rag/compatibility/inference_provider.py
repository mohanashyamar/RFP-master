"""Map catalog model ids to embedding/rerank inference backend providers."""

from __future__ import annotations

from local_rag.compatibility.catalog import get_model_spec
from local_rag.providers.inference_backend import KNOWN_CLOUD_BACKENDS

_MODEL_SERVER = "model_server"


def resolve_inference_provider(model_id: str) -> str:
    """Map catalog model id to embedding/rerank inference backend."""
    spec = get_model_spec(model_id)
    if spec is None or not (spec.cloud_model_id or "").strip():
        return _MODEL_SERVER
    provider = (spec.cloud_inference_provider or "").strip()
    if provider in KNOWN_CLOUD_BACKENDS:
        return provider
    return _MODEL_SERVER
