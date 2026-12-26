"""Build configured retrieval providers for SearchOrchestrator."""

from __future__ import annotations

import os
from dataclasses import dataclass

from local_rag.core.rag_config import RetrievalConfig
from local_rag.logger import log
from local_rag.retrieval.providers.bm25_sparse import BM25SparseProvider
from local_rag.retrieval.providers.chroma_dense import ChromaDenseProvider
from local_rag.retrieval.providers.protocol import RetrievalProvider
from local_rag.vectorstore.cache import get_db

_DEFAULT_PROVIDERS = ("chroma-dense", "bm25-sparse")
_BACKEND_DEFAULT_DENSE = {
    "chroma": "chroma-dense",
    "pgvector": "pgvector-dense",
    "qdrant": "qdrant-dense",
}


def _provider_names_from_manifest() -> tuple[str, ...] | None:
    try:
        from local_rag.runtime_config.state import get_request_manifest

        manifest = get_request_manifest()
    except Exception:
        return None
    if manifest is None:
        return None
    retrieval = getattr(manifest, "retrieval", None)
    if not isinstance(retrieval, dict):
        return None
    providers = retrieval.get("providers")
    if not isinstance(providers, list):
        return None
    names = tuple(str(p).strip() for p in providers if str(p).strip())
    return names or None


def _default_provider_names() -> tuple[str, ...]:
    manifest_names = _provider_names_from_manifest()
    if manifest_names:
        return manifest_names
    raw = os.getenv("RETRIEVAL_PROVIDERS", "").strip()
    if not raw:
        try:
            from local_rag.runtime_config.resolver import get_runtime_config

            raw = str(get_runtime_config().get("RETRIEVAL_PROVIDERS", "") or "").strip()
        except Exception:
            raw = ""
    if raw:
        return _parse_provider_names(raw)
    try:
        from local_rag.index.registry import resolve_backend_name
        from local_rag.runtime_config.state import get_request_manifest

        manifest = get_request_manifest()
        index = getattr(manifest, "index", None) if manifest is not None else None
        backend = resolve_backend_name(index if isinstance(index, dict) else None)
        dense = _BACKEND_DEFAULT_DENSE.get(backend, "chroma-dense")
        return (dense, "bm25-sparse")
    except Exception as exc:
        log.warning("[retrieval] Provider manifest resolution failed: %s", exc)
        return _DEFAULT_PROVIDERS


def _parse_provider_names(raw: str) -> tuple[str, ...]:
    names = tuple(part.strip() for part in raw.split(",") if part.strip())
    return names or _DEFAULT_PROVIDERS


@dataclass(frozen=True)
class WeightedProvider:
    provider: RetrievalProvider
    weight: float


def _weight_for_name(name: str, cfg: RetrievalConfig) -> float:
    if name in {"chroma-dense", "pgvector-dense", "qdrant-dense", "qdrant-hybrid"}:
        return cfg.rrf_weight_dense
    if name in {"bm25-sparse", "elastic-sparse"}:
        return cfg.rrf_weight_sparse
    return 1.0


def _build_provider_by_name(name: str) -> RetrievalProvider | None:
    if name == "chroma-dense":
        return ChromaDenseProvider(get_db())
    if name == "bm25-sparse":
        from local_rag.index.bm25_sidecar import get_bm25_sidecar

        return BM25SparseProvider(get_bm25_sidecar())
    if name == "elastic-sparse":
        from local_rag.retrieval.providers.elastic_sparse import ElasticSparseProvider

        return ElasticSparseProvider()
    if name == "pgvector-dense":
        from local_rag.retrieval.providers.pgvector_dense import PgVectorDenseProvider

        return PgVectorDenseProvider()
    if name == "qdrant-dense":
        from local_rag.retrieval.providers.qdrant_dense import QdrantDenseProvider

        return QdrantDenseProvider()
    if name == "qdrant-hybrid":
        from local_rag.retrieval.providers.qdrant_hybrid import QdrantHybridProvider

        return QdrantHybridProvider()
    return None


def build_weighted_providers(cfg: RetrievalConfig) -> list[WeightedProvider]:
    names = _default_provider_names()
    out: list[WeightedProvider] = []
    for name in names:
        provider = _build_provider_by_name(name)
        if provider is None:
            log.warning("[retrieval] Unknown provider skipped name=%s", name)
            continue
        out.append(WeightedProvider(provider=provider, weight=_weight_for_name(name, cfg)))
    if not out:
        out.append(WeightedProvider(provider=ChromaDenseProvider(get_db()), weight=cfg.rrf_weight_dense))
    return out


def get_bm25_provider(providers: list[WeightedProvider]) -> BM25SparseProvider | None:
    for item in providers:
        if isinstance(item.provider, BM25SparseProvider):
            return item.provider
    return None
