"""Normalize manifest inference provider values to model-server HTTP."""

from __future__ import annotations

_MODEL_SERVER = "model_server"
_LEGACY_ALIASES = frozenset({"local", "cloud", "provider"})


def normalize_inference_provider(value: str | None) -> str:
    """Map legacy local/cloud manifest values to ``model_server``."""
    raw = (value or "").strip().lower()
    if not raw or raw in _LEGACY_ALIASES:
        return _MODEL_SERVER
    if raw == _MODEL_SERVER:
        return _MODEL_SERVER
    return _MODEL_SERVER
