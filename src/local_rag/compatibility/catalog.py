"""Load curated model catalog from models/catalog.json."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from local_rag import config
from local_rag.compatibility.types import ModelSpec

_CATALOG_PATH = config.PROJECT_ROOT / "models" / "catalog.json"


@lru_cache(maxsize=1)
def load_catalog() -> dict[str, ModelSpec]:
    if not _CATALOG_PATH.is_file():
        return {}
    data = json.loads(_CATALOG_PATH.read_text(encoding="utf-8"))
    models = data.get("models") or []
    return {str(m["id"]): ModelSpec.from_dict(m) for m in models}


def get_model_spec(model_id: str) -> ModelSpec | None:
    return load_catalog().get(model_id)


def catalog_path() -> Path:
    return _CATALOG_PATH


def clear_catalog_cache() -> None:
    """Invalidate cached catalog after models are added on disk (e.g. download)."""
    load_catalog.cache_clear()
