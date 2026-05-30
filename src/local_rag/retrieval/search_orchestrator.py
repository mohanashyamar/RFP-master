"""Fan-out hybrid search across configured retrieval providers."""

from __future__ import annotations

from local_rag.core.rag_config import RetrievalConfig
from local_rag.index.fusion import weighted_rrf_fusion_multi
from local_rag.index.types import SearchResult
from local_rag.retrieval.providers.bm25_sparse import BM25SparseProvider
from local_rag.retrieval.providers.chroma_dense import ChromaDenseProvider
from local_rag.retrieval.providers.registry import WeightedProvider, build_weighted_providers, get_bm25_provider
from local_rag.runtime_config.access import active_rag_config


class SearchOrchestrator:
    """Run N retrieval providers and fuse with weighted RRF."""

    def __init__(
        self,
        providers: list[WeightedProvider] | None = None,
        *,
        retrieval: RetrievalConfig | None = None,
    ) -> None:
        cfg = retrieval or active_rag_config().retrieval
        self._retrieval = cfg
        self._providers = providers if providers is not None else build_weighted_providers(cfg)

    def reload_providers(self) -> None:
        for item in self._providers:
            item.provider.reload()

    def search(
        self,
        query: str,
        top_k: int,
        filters: dict | None = None,
    ) -> list[SearchResult]:
        ranked_lists: list[tuple[list[SearchResult], float]] = []
        dense_hits: list[SearchResult] = []
        sparse_hits: list[SearchResult] = []
        for item in self._providers:
            if not item.provider.is_ready():
                ranked_lists.append(([], item.weight))
                continue
            hits = item.provider.search(query, top_k, filters)
            if isinstance(item.provider, ChromaDenseProvider):
                dense_hits = hits
            elif isinstance(item.provider, BM25SparseProvider):
                sparse_hits = hits
            ranked_lists.append((hits, item.weight))
        bm25 = get_bm25_provider(self._providers)
        if bm25 is not None and dense_hits and sparse_hits:
            bm25.align_chunk_ids(dense_hits, sparse_hits)
        return weighted_rrf_fusion_multi(
            ranked_lists,
            k=self._retrieval.rrf_k,
        )
