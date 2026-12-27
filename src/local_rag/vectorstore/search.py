"""Hybrid retrieval: query expansion, dense+sparse fusion, diagnostics."""

from __future__ import annotations

from local_rag.core.rag_config import RetrievalConfig
from local_rag.runtime_config.access import active_rag_config
from local_rag.index.fusion import result_fusion_key as _result_fusion_key
from local_rag.retrieval.search_orchestrator import SearchOrchestrator
from local_rag.index.types import DEFAULT_TOP_N, SearchDiagnostics, SearchResult
from local_rag.logger import log
from local_rag.vectorstore.cache import get_db
from local_rag.vectorstore.revision import sync_vectorstore_if_kb_rebuilt_externally
from local_rag.vectorstore.search_expansion import (
    expand_full_query,
    expand_hyde_query,
    expand_minimal_query,
    merge_extra_variants,
)


def _active_backend() -> str:
    from local_rag.index.runtime_status import active_backend_name

    return active_backend_name()


def is_ready() -> bool:
    if _active_backend() == "chroma":
        return get_db().is_ready()
    from local_rag.index.runtime_status import active_vector_store_ready

    return active_vector_store_ready()


def load() -> bool:
    if _active_backend() == "chroma":
        return get_db().load()
    from local_rag.index.bm25_sidecar import get_bm25_sidecar
    from local_rag.index.runtime_status import load_active_vector_store

    loaded = load_active_vector_store()
    if loaded:
        get_bm25_sidecar().reload_payload()
    return loaded


def status():
    if _active_backend() == "chroma":
        return get_db().status()
    from local_rag.index.runtime_status import active_vector_store_status

    return active_vector_store_status()


def expand_query_for_search(
    query: str,
    extra: list[str] | None = None,
    mode: str | None = None,
):
    from local_rag.query_expansion import expand_query

    retrieval = active_rag_config().retrieval
    variant_mode = (mode or retrieval.query_variant_mode).strip().lower()
    if variant_mode == "minimal":
        return expand_minimal_query(query, extra)
    if variant_mode == "hyde":
        return expand_hyde_query(query, extra, expand_query_for_search)
    if variant_mode == "full":
        return expand_full_query(query, extra)
    return merge_extra_variants(expand_query(query), extra)


def make_query_variants(
    query: str,
    extra: list[str] | None = None,
    mode: str | None = None,
) -> list[str]:
    return expand_query_for_search(query, extra, mode).search_variants


def _fused_hits_for_query(
    query: str,
    fetch_n: int,
    where: dict | None,
    retrieval: RetrievalConfig | None = None,
    *,
    rrf_dense_weight: float | None = None,
    rrf_sparse_weight: float | None = None,
) -> list[SearchResult]:
    cfg = retrieval or active_rag_config().retrieval
    from local_rag.index.embedding_functions import get_selected_embedding_model
    from local_rag.vectorstore.query_cache import get_hybrid_query_cache, query_cache_enabled

    if query_cache_enabled():
        cache = get_hybrid_query_cache()
        key = cache.make_key(
            embedding_model=get_selected_embedding_model(),
            query=query,
            top_k=fetch_n,
            where=where,
            rrf_dense_weight=rrf_dense_weight,
            rrf_sparse_weight=rrf_sparse_weight,
        )
        cached = cache.get(key)
        if cached is not None:
            return cached
    orchestrator = SearchOrchestrator(
        retrieval=cfg,
        rrf_dense_weight=rrf_dense_weight,
        rrf_sparse_weight=rrf_sparse_weight,
    )
    hits = orchestrator.search(query, fetch_n, where)
    if query_cache_enabled():
        cache.set(key, hits)
    return hits


def _collect_variant_hits(
    queries: list[str],
    fetch_n: int,
    where: dict | None,
    pool_cap: int,
    retrieval: RetrievalConfig | None = None,
    *,
    rrf_dense_weight: float | None = None,
    rrf_sparse_weight: float | None = None,
) -> tuple[list[SearchResult], int]:
    best: dict[str, SearchResult] = {}
    variant_failures = 0
    for query in queries:
        try:
            fused_hits = _fused_hits_for_query(
                query,
                fetch_n,
                where,
                retrieval,
                rrf_dense_weight=rrf_dense_weight,
                rrf_sparse_weight=rrf_sparse_weight,
            )
            for hit in fused_hits:
                key = _result_fusion_key(hit)
                existing = best.get(key)
                if existing is None or hit.vector_score > existing.vector_score:
                    best[key] = hit
        except RuntimeError as runtime_error:
            from local_rag.security.log_policy import format_query_for_log

            log.error(
                "[vectorstore] Engine execution error on query %s: %s",
                format_query_for_log(query),
                runtime_error,
            )
            variant_failures += 1
            continue
        except Exception as exc:
            from local_rag.security.log_policy import format_query_for_log

            log.warning(
                "[vectorstore] Query variant failed %s: %s",
                format_query_for_log(query),
                exc,
            )
            variant_failures += 1
            continue
    results = list(best.values())
    results.sort(key=lambda row: row.vector_score, reverse=True)
    return results[:pool_cap], variant_failures


def search_with_diagnostics(
    queries: list[str],
    top_n: int = DEFAULT_TOP_N,
    where: dict | None = None,
    *,
    rrf_dense_weight: float | None = None,
    rrf_sparse_weight: float | None = None,
) -> tuple[list[SearchResult], SearchDiagnostics]:
    from local_rag.index.runtime_status import (
        active_backend_name,
        active_dense_chunk_count,
        active_vector_store_ready,
    )

    if not active_vector_store_ready():
        raise RuntimeError("Vector store not loaded. Call vectorstore.load() first.")
    if active_backend_name() == "chroma":
        sync_vectorstore_if_kb_rebuilt_externally()
        if not active_vector_store_ready():
            raise RuntimeError("Vector store not loaded after KB sync. Call vectorstore.load() first.")
    retrieval = active_rag_config().retrieval
    chunk_count = active_dense_chunk_count()
    if chunk_count <= 0:
        return [], SearchDiagnostics(
            variant_count=len(queries),
            variant_failures=0,
            candidate_count=0,
        )
    fetch_n = min(max(retrieval.vector_fetch_per_query, top_n), chunk_count)
    pool_cap = top_n * retrieval.rerank_pool_multiplier
    bounded, variant_failures = _collect_variant_hits(
        queries,
        fetch_n,
        where,
        pool_cap,
        retrieval,
        rrf_dense_weight=rrf_dense_weight,
        rrf_sparse_weight=rrf_sparse_weight,
    )
    return bounded, SearchDiagnostics(
        variant_count=len(queries),
        variant_failures=variant_failures,
        candidate_count=len(bounded),
    )


def search(
    queries: list[str],
    top_n: int = DEFAULT_TOP_N,
    where: dict | None = None,
) -> list[SearchResult]:
    results, _ = search_with_diagnostics(queries, top_n=top_n, where=where)
    return results


def hybrid_search(
    query: str,
    *,
    top_n: int = DEFAULT_TOP_N,
    where: dict | None = None,
) -> tuple[list[SearchResult], SearchDiagnostics]:
    return search_with_diagnostics([query], top_n=top_n, where=where)
