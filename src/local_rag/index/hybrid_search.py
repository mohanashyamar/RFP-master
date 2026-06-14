"""Backend-neutral hybrid search via SearchOrchestrator."""

from __future__ import annotations

from local_rag.index.types import SearchDiagnostics, SearchResult
from local_rag.retrieval.search_orchestrator import SearchOrchestrator
from local_rag.runtime_config.access import active_rag_config
from local_rag.vectorstore.revision import sync_vectorstore_if_kb_rebuilt_externally


def run_hybrid_search(
    query: str,
    *,
    top_n: int = 10,
    where: dict | None = None,
) -> tuple[list[SearchResult], SearchDiagnostics]:
    """Run configured dense+sparse providers and fuse with weighted RRF."""
    sync_vectorstore_if_kb_rebuilt_externally()
    cfg = active_rag_config().retrieval
    orchestrator = SearchOrchestrator(retrieval=cfg)
    hits = orchestrator.search(query, top_n, where)
    return hits, SearchDiagnostics(
        variant_count=1,
        variant_failures=0,
        candidate_count=len(hits),
    )
