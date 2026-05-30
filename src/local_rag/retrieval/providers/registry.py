"""Build configured retrieval providers for SearchOrchestrator."""

from __future__ import annotations

import os
from dataclasses import dataclass

from local_rag.core.rag_config import RetrievalConfig
from local_rag.retrieval.providers.bm25_sparse import BM25SparseProvider
from local_rag.retrieval.providers.chroma_dense import ChromaDenseProvider
from local_rag.retrieval.providers.protocol import RetrievalProvider
from local_rag.vectorstore.cache import get_db

_DEFAULT_PROVIDERS = ("chroma-dense", "bm25-sparse")


@dataclass(frozen=True)
class WeightedProvider:
    provider: RetrievalProvider
    weight: float


def _parse_provider_names(raw: str) -> tuple[str, ...]:
    names = tuple(part.strip() for part in raw.split(",") if part.strip())
    return names or _DEFAULT_PROVIDERS


def _weight_for_name(name: str, cfg: RetrievalConfig) -> float:
    if name == "chroma-dense":
        return cfg.rrf_weight_dense
    if name == "bm25-sparse":
        return cfg.rrf_weight_sparse
    return 1.0


def build_weighted_providers(cfg: RetrievalConfig) -> list[WeightedProvider]:
    raw = os.getenv("RETRIEVAL_PROVIDERS", "").strip()
    names = _parse_provider_names(raw)
    store = get_db()
    registry: dict[str, RetrievalProvider] = {
        "chroma-dense": ChromaDenseProvider(store),
        "bm25-sparse": BM25SparseProvider(store),
    }
    from local_rag.retrieval.providers.elastic_sparse import ElasticSparseProvider
    from local_rag.retrieval.providers.qdrant_hybrid import QdrantHybridProvider

    registry["elastic-sparse"] = ElasticSparseProvider()
    registry["qdrant-hybrid"] = QdrantHybridProvider()
    out: list[WeightedProvider] = []
    for name in names:
        provider = registry.get(name)
        if provider is None:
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
