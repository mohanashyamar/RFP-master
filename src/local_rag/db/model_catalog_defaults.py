"""Default embedding/rerank repo_ids from model_catalog or seed JSON."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from local_rag.db.model_catalog_types import ModelClass, ModelStatus


def _seed_catalog_path() -> Path:
    return Path(__file__).resolve().parents[3] / "alembic" / "seeds" / "catalog.json"


@lru_cache(maxsize=1)
def _seed_models_by_role() -> dict[str, list[str]]:
    path = _seed_catalog_path()
    if not path.is_file():
        return {"embedding": [], "rerank": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    models = data.get("models") or []
    embedding: list[str] = []
    rerank: list[str] = []
    for entry in models:
        if not isinstance(entry, dict) or not entry.get("id"):
            continue
        role = str(entry.get("role") or "embedding").strip().lower()
        repo_id = str(entry["id"])
        if role == "rerank":
            rerank.append(repo_id)
        elif role == "embedding":
            embedding.append(repo_id)
    return {"embedding": embedding, "rerank": rerank}


def _first_active_repo_id(model_class: ModelClass) -> str | None:
    from local_rag.db.model_catalog_store import is_model_catalog_enabled, list_catalog_rows

    if is_model_catalog_enabled():
        try:
            rows = list_catalog_rows(status=ModelStatus.ACTIVE, model_class=model_class)
        except Exception:
            rows = []
        if rows:
            return rows[0].repo_id
    seed = _seed_models_by_role()
    if model_class == ModelClass.OFFLINE_RERANKING:
        return seed["rerank"][0] if seed["rerank"] else None
    if model_class == ModelClass.OFFLINE_EMBEDDING:
        return seed["embedding"][0] if seed["embedding"] else None
    return None


def default_embedding_repo_id() -> str | None:
    return _first_active_repo_id(ModelClass.OFFLINE_EMBEDDING)


def default_reranker_repo_id() -> str | None:
    return _first_active_repo_id(ModelClass.OFFLINE_RERANKING)


def default_chunk_tokens_for_embedding(repo_id: str | None) -> int:
    if not repo_id:
        return 1024
    from local_rag.compatibility.catalog import get_model_spec

    spec = get_model_spec(repo_id)
    if spec is None:
        return 1024
    if spec.recommended_chunk_tokens:
        return int(spec.recommended_chunk_tokens)
    max_tokens = spec.max_input_tokens
    if max_tokens:
        return min(1024, max(256, int(max_tokens * 0.5)))
    return 1024


def default_overlap_tokens_for_embedding(repo_id: str | None, chunk_tokens: int) -> int:
    if not repo_id:
        return max(64, chunk_tokens // 8)
    from local_rag.compatibility.catalog import get_model_spec

    spec = get_model_spec(repo_id)
    if spec and spec.recommended_overlap_tokens:
        return int(spec.recommended_overlap_tokens)
    return max(64, chunk_tokens // 8)
