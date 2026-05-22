"""Managed local model folder layout under ``models/local/``."""

from __future__ import annotations

import re
from pathlib import Path

from local_rag import config

_LOCAL_ROOT = "models/local"


def local_models_root() -> Path:
    return config.PROJECT_ROOT / _LOCAL_ROOT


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
