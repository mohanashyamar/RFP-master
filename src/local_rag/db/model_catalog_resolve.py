"""Resolve runtime model ids and catalog rows for factories."""

from __future__ import annotations

from typing import Any

from local_rag.core.rag_config import RAGConfig
from local_rag.db.model_catalog_store import get_active_model, get_catalog_row_by_repo_id
from local_rag.db.model_catalog_types import ModelCatalogRow, ModelClass, ModelNotReadyError
from local_rag.logger import log


def _manifest_model(manifest: dict[str, Any] | None, *path: str) -> str:
    if not manifest:
        return ""
    node: Any = manifest
    for key in path:
        if not isinstance(node, dict):
            return ""
        node = node.get(key)
    return str(node or "").strip()


def resolve_embedding_repo_id(
    *,
    model_id: str | None = None,
    cfg: RAGConfig | None = None,
    manifest: dict[str, Any] | None = None,
) -> str:
    from local_rag.org.context import get_active_org_id

    oid = get_active_org_id()
    mid = (model_id or "").strip()
    if not mid and cfg is not None:
        mid = (cfg.models.embedding_model or "").strip()
    if not mid:
        mid = _manifest_model(manifest, "embedding", "model")
    if mid:
        row = get_catalog_row_by_repo_id(
            mid,
            model_class=ModelClass.OFFLINE_EMBEDDING,
            active_only=True,
            org_id=oid,
        )
        if row is None:
            row = get_catalog_row_by_repo_id(mid, active_only=True, org_id=oid)
        if row is not None:
            return row.repo_id
        return mid
    row = get_active_model(ModelClass.OFFLINE_EMBEDDING)
    return row.repo_id


def resolve_reranker_repo_id(
    *,
    model_id: str | None = None,
    cfg: RAGConfig | None = None,
    manifest: dict[str, Any] | None = None,
) -> str:
    from local_rag.org.context import get_active_org_id

    oid = get_active_org_id()
    mid = (model_id or "").strip()
    if not mid and cfg is not None:
        mid = (cfg.models.reranker_model or "").strip()
    if not mid:
        mid = _manifest_model(manifest, "retrieval", "rerank", "model")
    if mid:
        row = get_catalog_row_by_repo_id(
            mid,
            model_class=ModelClass.OFFLINE_RERANKING,
            active_only=True,
            org_id=oid,
        )
        if row is None:
            row = get_catalog_row_by_repo_id(mid, active_only=True, org_id=oid)
        if row is not None:
            return row.repo_id
        return mid
    row = get_active_model(ModelClass.OFFLINE_RERANKING)
    return row.repo_id


def catalog_row_for_repo(repo_id: str) -> ModelCatalogRow | None:
    from local_rag.org.context import get_active_org_id

    oid = get_active_org_id()
    row = get_catalog_row_by_repo_id(repo_id, active_only=True, org_id=oid)
    if row is not None:
        return row
    return get_catalog_row_by_repo_id(repo_id, org_id=oid)


def resolve_llm_catalog_row(
    model_name: str,
    *,
    org_id: str | None = None,
) -> ModelCatalogRow | None:
    name = (model_name or "").strip()
    if not name:
        return None
    oid = org_id
    if oid is None:
        try:
            from local_rag.org.context import get_active_org_id

            oid = get_active_org_id()
        except Exception:
            oid = None
    for model_class in (ModelClass.ONLINE_LLM, ModelClass.OFFLINE_LLM):
        row = get_catalog_row_by_repo_id(
            name,
            model_class=model_class,
            active_only=True,
            org_id=oid,
        )
        if row is not None:
            return row
    return get_catalog_row_by_repo_id(name, active_only=True, org_id=oid)


def require_active_catalog_row(repo_id: str, model_class: ModelClass) -> ModelCatalogRow:
    row = get_catalog_row_by_repo_id(repo_id, model_class=model_class, active_only=True)
    if row is None:
        log.error(
            "No active catalog row for repo_id=%s class=%s",
            repo_id,
            model_class.value,
        )
        raise ModelNotReadyError(
            f"No active {model_class.value} model configured for {repo_id!r}."
        )
    return row
