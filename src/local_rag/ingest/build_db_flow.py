"""Orchestration helpers for build_database (Sonar cognitive-complexity)."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from local_rag.ingest.bm25_rebuild import rebuild_bm25_after_ingest
from local_rag.ingest.build_db_run import IngestRunStats, run_staged_file_ingest
from local_rag.ingest.cancel import CANCELLED_ERROR, IngestCancelToken
from local_rag.ingest.errors import IngestCancelled
from local_rag.ingest.file_state import FileHashTracker, save_file_hashes
from local_rag.ingest.index_persist import open_ingest_collection
from local_rag.ingest.pipeline_scope import resolve_ingest_project_id
from local_rag.ingest.source_key import ingest_source_key
from local_rag.ingest.sweep import sweep_removed_sources
from local_rag.ingest.types import IngestResult
from local_rag.ingest.pipeline_log import (
    log_ingest_pipeline_complete,
    log_step3_incremental,
    log_step4_chunking,
    log_step5_summary,
)
from local_rag.logger import log
from local_rag.vectorstore import bump_kb_revision_marker

_PROGRESS_TOTAL = 5


def prepare_ingest_org_context(ctx: object | None) -> None:
    """Set active org for ingest."""
    from local_rag.org.context import get_active_org_id, set_active_org_id
    from local_rag.org.isolation import require_org_for_ingest

    ingest_project_id = resolve_ingest_project_id(ctx)
    org_id = require_org_for_ingest(ingest_project_id)
    if get_active_org_id() is None:
        set_active_org_id(org_id)


def ingest_result_for_setup_errors(
    setup_errors: list[str],
    *,
    started: float,
    dry_run: bool,
    files: list[str] | None,
) -> IngestResult | None:
    if not setup_errors:
        return None
    for message in setup_errors:
        log.error(message)
    if files is None:
        raise SystemExit(1)
    return IngestResult(
        added=0,
        deleted=0,
        unchanged=0,
        quarantined=0,
        errors=setup_errors,
        elapsed_ms=(time.perf_counter() - started) * 1000.0,
        bm25_ready=False,
        dry_run=dry_run,
    )


def ingest_result_if_no_files(
    all_files: list[Path],
    setup_errors: list[str],
    *,
    started: float,
    dry_run: bool,
) -> IngestResult | None:
    if all_files:
        return None
    log.warning("No matching files found to ingest.")
    return IngestResult(
        added=0,
        deleted=0,
        unchanged=0,
        quarantined=0,
        errors=setup_errors,
        elapsed_ms=(time.perf_counter() - started) * 1000.0,
        bm25_ready=False,
        dry_run=dry_run,
    )


def _run_bm25_rebuild(
    collection,
    stats: IngestRunStats,
    *,
    clean_first: bool,
    cfg,
    dense_store=None,
) -> tuple[bool, float]:
    return rebuild_bm25_after_ingest(
        collection,
        clean_first=clean_first,
        added_chunk_ids=stats.added_chunk_ids,
        deleted_chunk_ids=stats.deleted_chunk_ids,
        db_path=cfg.active_bm25_path(),
        dense_store=dense_store,
    )


def _resolve_bm25_sources(collection, dense_store):
    if collection is not None and hasattr(collection, "get"):
        return collection, None
    return None, dense_store or collection


def _sweep_stale_sources(
    collection,
    *,
    all_files: list[Path],
    roots: list[Path] | None,
    effective_sweep: bool,
    dry_run: bool,
    project_id: str | None,
    stats: IngestRunStats,
    dense_store=None,
) -> None:
    if not effective_sweep or dry_run:
        return
    active_keys = {ingest_source_key(path, staging_roots=roots) for path in all_files}
    if collection is not None and hasattr(collection, "get"):
        swept, swept_ids, swept_sources = sweep_removed_sources(collection, active_keys)
    else:
        from local_rag.ingest.sweep import sweep_removed_sources_store

        swept, swept_ids, swept_sources = sweep_removed_sources_store(collection, active_keys)
    stats.deleted += swept
    stats.deleted_chunk_ids.extend(swept_ids)
    if project_id and swept_sources:
        hash_tracker = FileHashTracker(project_id)
        hash_tracker.remove_keys(swept_sources)
        hash_tracker.flush()


def _log_ingest_complete(
    stats: IngestRunStats,
    collection,
    *,
    ingested_at: str,
    cfg,
    bm25_ready: bool,
    bm25_ms: float,
) -> None:
    log_ingest_pipeline_complete(
        stats,
        collection,
        ingested_at=ingested_at,
        cfg=cfg,
        bm25_ready=bm25_ready,
        bm25_ms=bm25_ms,
    )


def _cancelled_ingest_result(
    *,
    setup_errors: list[str],
    stats: IngestRunStats,
    started: float,
    dry_run: bool,
    clean_guard,
    collection,
    dense_store,
    clean_first: bool,
    cfg,
    emit_progress: Callable[[str, int, int], None],
) -> IngestResult:
    all_errors = setup_errors + stats.errors + [CANCELLED_ERROR]
    elapsed = (time.perf_counter() - started) * 1000.0
    if clean_guard is not None:
        clean_guard.discard_backup()
    bm25_ready = False
    bm25_ms = 0.0
    index_consistent = True
    if not dry_run:
        chroma_col, bm25_store = _resolve_bm25_sources(collection, dense_store)
        if chroma_col is not None or bm25_store is not None:
            try:
                bm25_ready, bm25_ms = _run_bm25_rebuild(
                    chroma_col, stats, clean_first=clean_first, cfg=cfg, dense_store=bm25_store,
                )
                index_consistent = bm25_ready
                log.warning(
                    "Ingest cancelled — BM25 rebuilt for chunks committed before cancel."
                )
            except Exception as exc:
                index_consistent = False
                log.warning(
                    "Ingest cancelled — BM25 rebuild failed (%s); hybrid search may be stale.",
                    exc,
                )
            if bm25_ready and (
                stats.added > 0
                or stats.deleted > 0
                or stats.added_chunk_ids
                or stats.deleted_chunk_ids
            ):
                bump_kb_revision_marker()
    emit_progress("cancelled", _PROGRESS_TOTAL, _PROGRESS_TOTAL)
    return IngestResult(
        added=stats.added,
        deleted=stats.deleted,
        unchanged=stats.unchanged,
        quarantined=stats.quarantined,
        errors=all_errors,
        elapsed_ms=elapsed,
        bm25_ready=bm25_ready,
        bm25_rebuild_ms=bm25_ms,
        cancelled=True,
        index_consistent=index_consistent,
        dry_run=dry_run,
    )


def _ingest_into_collection(
    *,
    all_files: list[Path],
    collection,
    embedding_fn,
    clean_first: bool,
    dry_run: bool,
    effective_sweep: bool,
    project_id: str | None,
    roots: list[Path] | None,
    cancel_token: IngestCancelToken | None,
    cfg,
    emit_progress: Callable[[str, int, int], None],
    emit_note: Callable[[str], None] | None = None,
    dense_store=None,
) -> tuple[IngestRunStats, str, bool, float]:
    emit_progress("collection", 2, _PROGRESS_TOTAL)
    log_step3_incremental(cfg, len(all_files), project_id=project_id)
    ingested_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    emit_progress("parse", 3, _PROGRESS_TOTAL)
    log_step4_chunking(cfg)
    stats = run_staged_file_ingest(
        all_files,
        collection,
        embedding_fn,
        ingested_at=ingested_at,
        on_progress=emit_progress,
        project_id=project_id,
        clean_first=clean_first,
        staging_roots=roots,
        cancel_token=cancel_token,
        dry_run=dry_run,
        on_note=emit_note,
    )
    _sweep_stale_sources(
        collection,
        all_files=all_files,
        roots=roots,
        effective_sweep=effective_sweep,
        dry_run=dry_run,
        project_id=project_id,
        stats=stats,
        dense_store=dense_store,
    )
    if stats.added == 0 and stats.deleted == 0:
        log.info("      No chunk adds or deletes (all staged content unchanged).")
    log_step5_summary(stats.added, stats.deleted, collection, dry_run=dry_run)
    bm25_ready = False
    bm25_ms = 0.0
    if not dry_run:
        emit_progress("bm25", 4, _PROGRESS_TOTAL)
        chroma_col, bm25_store = _resolve_bm25_sources(collection, dense_store)
        bm25_ready, bm25_ms = _run_bm25_rebuild(
            chroma_col, stats, clean_first=clean_first, cfg=cfg, dense_store=bm25_store,
        )
    emit_progress("done", _PROGRESS_TOTAL, _PROGRESS_TOTAL)
    if not dry_run:
        _log_ingest_complete(
            stats,
            collection,
            ingested_at=ingested_at,
            cfg=cfg,
            bm25_ready=bm25_ready,
            bm25_ms=bm25_ms,
        )
        bump_kb_revision_marker()
    if stats.quarantined:
        log.info(f"      Quarantined chunks (content safety): {stats.quarantined}")
    return stats, ingested_at, bm25_ready, bm25_ms


def execute_ingest_pipeline(
    *,
    all_files: list[Path],
    clean_first: bool,
    dry_run: bool,
    effective_sweep: bool,
    project_id: str | None,
    roots: list[Path] | None,
    cancel_token: IngestCancelToken | None,
    setup_errors: list[str],
    started: float,
    embedding_fn,
    cfg,
    emit_progress: Callable[[str, int, int], None],
    emit_note: Callable[[str], None] | None = None,
) -> IngestResult:
    """Open collection, ingest staged files, rebuild BM25; handle cancel/rollback."""
    clean_guard = None
    collection = None
    dense_store = None
    ingest_target = None
    stats = IngestRunStats()
    try:
        collection, clean_guard, dense_store = open_ingest_collection(
            clean_first=clean_first and not dry_run,
            embedding_fn=embedding_fn,
            dry_run=dry_run,
        )
        ingest_target = collection if collection is not None else dense_store
        if not clean_first and not dry_run and collection is not None and collection.count() > 0:
            from local_rag.ingest.dimension_guard import assert_embedding_dimension_compatible
            from local_rag.providers.embedding.http_inference import HttpEmbeddingProvider
            from local_rag.index.embedding_functions import ProviderBackedEmbeddingFunction
            _model_id = cfg.models.embedding_model
            query_fn = ProviderBackedEmbeddingFunction(
                _model_id, HttpEmbeddingProvider(_model_id), is_query=True
            )
            assert_embedding_dimension_compatible(collection, query_fn)
        if clean_first and project_id and not dry_run:
            save_file_hashes(project_id, {})
        stats, _ingested_at, bm25_ready, bm25_ms = _ingest_into_collection(
            all_files=all_files,
            collection=ingest_target,
            embedding_fn=embedding_fn,
            clean_first=clean_first,
            dry_run=dry_run,
            effective_sweep=effective_sweep,
            project_id=project_id,
            roots=roots,
            cancel_token=cancel_token,
            cfg=cfg,
            emit_progress=emit_progress,
            emit_note=emit_note,
            dense_store=dense_store,
        )
        if clean_guard is not None:
            clean_guard.discard_backup()
        return IngestResult(
            added=stats.added,
            deleted=stats.deleted,
            unchanged=stats.unchanged,
            quarantined=stats.quarantined,
            errors=setup_errors + stats.errors,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
            bm25_ready=bm25_ready,
            bm25_rebuild_ms=bm25_ms,
            index_consistent=True,
            dry_run=dry_run,
        )
    except IngestCancelled:
        return _cancelled_ingest_result(
            setup_errors=setup_errors,
            stats=stats,
            started=started,
            dry_run=dry_run,
            clean_guard=clean_guard,
            collection=ingest_target,
            dense_store=dense_store,
            clean_first=clean_first,
            cfg=cfg,
            emit_progress=emit_progress,
        )
    except Exception:
        if clean_guard is not None:
            clean_guard.rollback(embedding_fn)
        raise
