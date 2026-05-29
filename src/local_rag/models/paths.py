"""Managed local model folder layout under ``models/local/``."""

from __future__ import annotations

import os
import re
from pathlib import Path

from local_rag import config

_LOCAL_ROOT = "models/local"
_REGISTRY_FALLBACK = ".cache/model-registry"


def local_models_root() -> Path:
    return config.PROJECT_ROOT / _LOCAL_ROOT


def _models_weights_root_writable() -> bool:
    root = local_models_root()
    try:
        root.mkdir(parents=True, exist_ok=True)
        probe = root / ".write_probe"
        probe.touch()
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def local_models_registry_root() -> Path:
    """Writable directory for ``registry.json`` (weights may be on a read-only bind mount)."""
    raw = os.getenv("LOCAL_MODELS_REGISTRY_DIR", "").strip()
    if raw:
        path = Path(raw).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path
    if _models_weights_root_writable():
        return local_models_root()
    fallback = (config.PROJECT_ROOT / _REGISTRY_FALLBACK).resolve()
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def safe_model_dir_name(model_id: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "-", model_id.strip()).strip("-")
    return cleaned or "model"


def model_local_dir(model_id: str) -> Path:
    return local_models_root() / safe_model_dir_name(model_id)


def resolve_model_reference(model_ref: str) -> Path | None:
    """Return a local directory if ``model_ref`` is installed under ``models/local/``."""
    ref = model_ref.strip()
    if not ref:
        return None
    path = Path(ref)
    if path.is_dir():
        return path.resolve()
    candidate = model_local_dir(ref)
    if candidate.is_dir():
        return candidate
    return None
