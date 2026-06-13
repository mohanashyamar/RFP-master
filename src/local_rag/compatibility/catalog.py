"""Load curated model catalog from Postgres."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from local_rag.compatibility.types import ModelSpec


@lru_cache(maxsize=1)
def _load_db_catalog() -> dict[str, ModelSpec]:
    from local_rag.db.model_catalog_store import (
        is_model_catalog_enabled,
        list_catalog_rows,
        row_to_model_spec_dict,
    )
    from local_rag.db.model_catalog_types import ModelStatus

    if not is_model_catalog_enabled():
        return {}
    specs: dict[str, ModelSpec] = {}
    for row in list_catalog_rows(status=ModelStatus.ACTIVE):
        specs[row.repo_id] = ModelSpec.from_dict(row_to_model_spec_dict(row))
    return specs


@lru_cache(maxsize=1)
def _load_seed_catalog() -> dict[str, ModelSpec]:
    path = Path(__file__).resolve().parents[3] / "alembic" / "seeds" / "catalog.json"
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    models = data.get("models") or []
    return {str(m["id"]): ModelSpec.from_dict(m) for m in models if isinstance(m, dict) and m.get("id")}


def load_catalog() -> dict[str, ModelSpec]:
    db_catalog = _load_db_catalog()
    if db_catalog:
        return db_catalog
    from local_rag.db.model_catalog_store import is_model_catalog_enabled

    if is_model_catalog_enabled():
        return {}
    return _load_seed_catalog()


def get_model_spec(model_id: str) -> ModelSpec | None:
    repo_id = (model_id or "").strip()
    if not repo_id:
        return None
    from local_rag.db.model_catalog_store import (
        get_catalog_row_by_repo_id,
        is_model_catalog_enabled,
        row_to_model_spec_dict,
    )

    if is_model_catalog_enabled():
        row = get_catalog_row_by_repo_id(repo_id, active_only=True)
        if row is not None:
            return ModelSpec.from_dict(row_to_model_spec_dict(row))
        return load_catalog().get(repo_id)
    return load_catalog().get(repo_id)


def clear_catalog_cache() -> None:
    """Invalidate cached catalog after admin provisioning changes."""
    _load_db_catalog.cache_clear()
    _load_seed_catalog.cache_clear()
