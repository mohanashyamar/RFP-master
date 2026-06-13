"""BM25 rebuild policy after Chroma ingest."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from local_rag.index.bm25_incremental import try_incremental_bm25_update
from local_rag.ingest.pipeline_log import log_bm25_rebuild_phase
from local_rag.logger import log
from local_rag.runtime_config.access import active_rag_config


def rebuild_bm25_after_ingest(
    collection: Any,
    *,
    clean_first: bool,
    added_chunk_ids: list[str],
    deleted_chunk_ids: list[str],
    db_path: Path | None = None,
    dense_store: Any | None = None,
) -> tuple[bool, float]:
    """
    Rebuild or incrementally update BM25.

    Returns:
        (bm25_ready, elapsed_ms)
    """
    from local_rag import config
    from local_rag.index.bm25_store import rebuild_bm25_from_collection

    target = db_path or config.active_bm25_path()
    cfg = active_rag_config()
    started = time.perf_counter()
    delta = len(added_chunk_ids) + len(deleted_chunk_ids)
    use_full = clean_first or cfg.ingest.full_bm25_rebuild
    if not use_full and delta > 0:
        if delta <= cfg.ingest.bm25_incremental_max_delta:
            if try_incremental_bm25_update(
                collection,
                db_path=target,
                added_ids=added_chunk_ids,
                deleted_ids=deleted_chunk_ids,
            ):
                elapsed_ms = (time.perf_counter() - started) * 1000.0
                log_bm25_rebuild_phase(
                    cfg,
                    strategy="incremental",
                    added=len(added_chunk_ids),
                    deleted=len(deleted_chunk_ids),
                    elapsed_ms=elapsed_ms,
                )
                return True, elapsed_ms
            log.info("BM25 incremental update unavailable — falling back to full rebuild.")
        else:
            log.info(
                "BM25 delta %s exceeds max %s — full rebuild.",
                delta,
                cfg.ingest.bm25_incremental_max_delta,
            )
    strategy = "full rebuild (clean_first)" if clean_first else "full rebuild"
    log.info("      Rebuilding BM25 keyword index from full corpus…")
    if collection is not None:
        rebuild_bm25_from_collection(collection, db_path=target)
    elif dense_store is not None:
        from local_rag.index.bm25_store import rebuild_bm25_from_dense_store
        from local_rag.org.context import get_active_org_id

        rebuild_bm25_from_dense_store(
            dense_store,
            db_path=target,
            org_id=get_active_org_id(),
        )
    else:
        log.warning("BM25 full rebuild skipped — no collection or dense store available.")
        return False, (time.perf_counter() - started) * 1000.0
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    log_bm25_rebuild_phase(
        cfg,
        strategy=strategy,
        added=len(added_chunk_ids),
        deleted=len(deleted_chunk_ids),
        elapsed_ms=elapsed_ms,
    )
    return True, elapsed_ms


def rebuild_bm25(collection) -> None:
    """Legacy entry: always full rebuild (tests and direct callers)."""
    from local_rag import config
    from local_rag.index.bm25_store import rebuild_bm25_from_collection

    log.info("      Rebuilding BM25 keyword index from full corpus…")
    rebuild_bm25_from_collection(collection, db_path=config.active_bm25_path())
