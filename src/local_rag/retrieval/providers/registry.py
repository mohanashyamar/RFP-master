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


def _default_provider_names() -> tuple[str, ...]:
    raw = os.getenv("RETRIEVAL_PROVIDERS", "").strip()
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
    if name == "bm25-sparse":
        return cfg.rrf_weight_sparse
    return 1.0


def build_weighted_providers(cfg: RetrievalConfig) -> list[WeightedProvider]:
    names = _default_provider_names()
    store = get_db()
    registry: dict[str, RetrievalProvider] = {
        "chroma-dense": ChromaDenseProvider(store),
        "bm25-sparse": BM25SparseProvider(store),
    }
    from local_rag.retrieval.providers.elastic_sparse import ElasticSparseProvider
    from local_rag.retrieval.providers.pgvector_dense import PgVectorDenseProvider
    from local_rag.retrieval.providers.qdrant_dense import QdrantDenseProvider
    from local_rag.retrieval.providers.qdrant_hybrid import QdrantHybridProvider

    registry["elastic-sparse"] = ElasticSparseProvider()
    registry["pgvector-dense"] = PgVectorDenseProvider()
    registry["qdrant-dense"] = QdrantDenseProvider()
    registry["qdrant-hybrid"] = QdrantHybridProvider()
    out: list[WeightedProvider] = []
    for name in names:
        provider = registry.get(name)
        if provider is None:
            log.warning("[retrieval] Unknown provider skipped name=%s", name)
            continue
        out.append(WeightedProvider(provider=provider, weight=_weight_for_name(name, cfg)))
    if not out:
        out.append(WeightedProvider(provider=ChromaDenseProvider(store), weight=cfg.rrf_weight_dense))
    return out


def get_bm25_provider(providers: list[WeightedProvider]) -> BM25SparseProvider | None:
    for item in providers:
        if isinstance(item.provider, BM25SparseProvider):
            return item.provider
    return None
