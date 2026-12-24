"""Orchestration helpers for build_database (Sonar cognitive-complexity)."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from local_rag.ingest.bm25_rebuild import rebuild_bm25_after_ingest
from local_rag.ingest.build_db_run import IngestRunStats, run_staged_file_ingest
from local_rag.ingest.cancel import CANCELLED_ERROR, PAUSED_ERROR, IngestCancelToken
from local_rag.ingest.errors import IngestCancelled, IngestPaused
from local_rag.ingest.file_state import FileHashTracker, save_file_hashes
from local_rag.ingest.index_persist import open_ingest_collection, resolve_ingest_backend_name
from local_rag.ingest.org_context import require_active_ingest_org_id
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


@dataclass
class IngestCollectionOptions:
    clean_first: bool
    dry_run: bool
    effective_sweep: bool
    project_id: str | None
    roots: list[Path] | None
    cancel_token: IngestCancelToken | None
    emit_progress: Callable[[str, int, int], None]
    emit_note: Callable[[str], None] | None
    dense_store: Any | None
    ingest_source: str


@dataclass
class IngestPipelineOptions:
    all_files: list[Path]
    clean_first: bool
    dry_run: bool
    effective_sweep: bool
    project_id: str | None
    roots: list[Path] | None
    cancel_token: IngestCancelToken | None
    setup_errors: list[str]
    started: float
    ingest_source: str = "api:ingest"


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
        raise RuntimeError("; ".join(setup_errors) or "Ingest setup failed")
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
) -> None:
    if not effective_sweep or dry_run:
        return
    org_id: str | None = None
    if project_id:
        try:
            org_id = require_active_ingest_org_id()
        except Exception as exc:
            log.warning(
                "sweep_removed_sources skipped: org context unavailable for project %s: %s",
                project_id,
                exc,
            )
            return
    if not org_id or not project_id:
        log.warning(
            "sweep_removed_sources skipped: org_id and project_id required for tenant-safe sweep "
            "(org_id=%r project_id=%r)",
            org_id,
            project_id,
        )
        return
    active_keys = {ingest_source_key(path, staging_roots=roots) for path in all_files}
    sweep_kwargs = {"org_id": org_id, "project_id": project_id}
    if collection is not None and hasattr(collection, "get"):
        swept, swept_ids, swept_sources = sweep_removed_sources(collection, active_keys, **sweep_kwargs)
    else:
        from local_rag.ingest.sweep import sweep_removed_sources_store

        swept, swept_ids, swept_sources = sweep_removed_sources_store(
            collection,
            active_keys,
            **sweep_kwargs,
        )
    stats.deleted += swept
    stats.deleted_chunk_ids.extend(swept_ids)
    if swept_sources:
        hash_tracker = FileHashTracker(project_id, org_id=org_id)
        hash_tracker.remove_keys(swept_sources)
        hash_tracker.flush()
        from local_rag.db.ingest_document_store import soft_delete_by_source_keys

        soft_delete_by_source_keys(org_id, project_id, swept_sources)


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


def _delete_committed_chunk_ids(target, chunk_ids: list[str]) -> None:
    if not chunk_ids or target is None:
        return
    if hasattr(target, "delete_by_ids"):
        target.delete_by_ids(chunk_ids)
        return
    if hasattr(target, "delete"):
        target.delete(ids=list(chunk_ids))


def _rollback_partial_ingest_chunks(collection, stats: IngestRunStats) -> None:
    if not stats.added_chunk_ids:
        return
    rollback_ids = list(stats.added_chunk_ids)
    try:
        _delete_committed_chunk_ids(collection, rollback_ids)
        stats.added = 0
        stats.added_chunk_ids.clear()
        log.warning(
            "Ingest cancelled — removed %d partially committed chunk(s) before BM25 rebuild.",
            len(rollback_ids),
        )
    except Exception as exc:
        log.warning(
            "Ingest cancelled — failed to delete partial chunks (%s); index may be inconsistent.",
            exc,
        )


def _rebuild_bm25_on_cancel(
    *,
    collection,
    dense_store,
    stats: IngestRunStats,
    clean_first: bool,
    cfg,
    dry_run: bool,
) -> tuple[bool, float, bool]:
    if dry_run:
        return False, 0.0, True
    chroma_col, bm25_store = _resolve_bm25_sources(collection, dense_store)
    if chroma_col is None and bm25_store is None:
        return False, 0.0, True
    try:
        bm25_ready, bm25_ms = _run_bm25_rebuild(
            chroma_col, stats, clean_first=clean_first, cfg=cfg, dense_store=bm25_store,
        )
        log.warning("Ingest cancelled — BM25 rebuilt for chunks committed before cancel.")
        if bm25_ready and (
            stats.added > 0
            or stats.deleted > 0
            or stats.added_chunk_ids
            or stats.deleted_chunk_ids
        ):
            bump_kb_revision_marker()
        return bm25_ready, bm25_ms, bm25_ready
    except Exception as exc:
        log.warning(
            "Ingest cancelled — BM25 rebuild failed (%s); hybrid search may be stale.",
            exc,
        )
        return False, 0.0, False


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
    project_id: str | None = None,
    org_id: str | None = None,
) -> IngestResult:
    all_errors = setup_errors + stats.errors + [CANCELLED_ERROR]
    elapsed = (time.perf_counter() - started) * 1000.0
    if clean_guard is not None:
        clean_guard.discard_backup()
    if not dry_run:
        _rollback_partial_ingest_chunks(collection, stats)
    bm25_ready, bm25_ms, index_consistent = _rebuild_bm25_on_cancel(
        collection=collection,
        dense_store=dense_store,
        stats=stats,
        clean_first=clean_first,
        cfg=cfg,
        dry_run=dry_run,
    )
    emit_progress("cancelled", _PROGRESS_TOTAL, _PROGRESS_TOTAL)
    return IngestResult(
        added=stats.added,
        deleted=stats.deleted,
        unchanged=stats.unchanged,
        quarantined=stats.quarantined,
        dropped=stats.dropped,
        errors=all_errors,
        elapsed_ms=elapsed,
        bm25_ready=bm25_ready,
        bm25_rebuild_ms=bm25_ms,
        cancelled=True,
        index_consistent=index_consistent,
        dry_run=dry_run,
        org_id=org_id,
        project_id=project_id,
        failed_files=list(stats.failed_files),
        failed_file_count=len(stats.failed_files),
        total_files=stats.total_files,
        file_outcomes=list(stats.file_outcomes),
        completed_paths=list(stats.completed_paths),
    )


def _paused_ingest_result(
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
    all_files: list[Path],
    project_id: str | None = None,
    org_id: str | None = None,
) -> IngestResult:
    remaining = [str(path) for path in all_files if str(path) not in set(stats.completed_paths)]
    all_errors = setup_errors + stats.errors + [PAUSED_ERROR]
    elapsed = (time.perf_counter() - started) * 1000.0
    if clean_guard is not None:
        clean_guard.discard_backup()
    bm25_ready = False
    bm25_ms = 0.0
    index_consistent = True
    if not dry_run and (stats.added > 0 or stats.deleted > 0):
        chroma_col, bm25_store = _resolve_bm25_sources(collection, dense_store)
        if chroma_col is not None or bm25_store is not None:
            try:
                bm25_ready, bm25_ms = _run_bm25_rebuild(
                    chroma_col, stats, clean_first=clean_first, cfg=cfg, dense_store=bm25_store,
                )
                index_consistent = bm25_ready
            except Exception as exc:
                index_consistent = False
                log.warning("Ingest paused — BM25 rebuild failed (%s).", exc)
            if bm25_ready:
                bump_kb_revision_marker()
    emit_progress("paused", _PROGRESS_TOTAL, _PROGRESS_TOTAL)
    return IngestResult(
        added=stats.added,
        deleted=stats.deleted,
        unchanged=stats.unchanged,
        quarantined=stats.quarantined,
        dropped=stats.dropped,
        errors=all_errors,
        elapsed_ms=elapsed,
        bm25_ready=bm25_ready,
        bm25_rebuild_ms=bm25_ms,
        paused=True,
        index_consistent=index_consistent,
        dry_run=dry_run,
        org_id=org_id,
        project_id=project_id,
        failed_files=list(stats.failed_files),
        failed_file_count=len(stats.failed_files),
        total_files=stats.total_files,
        file_outcomes=list(stats.file_outcomes),
        completed_paths=list(stats.completed_paths),
        remaining_paths=remaining,
    )


def _ingest_into_collection(
    *,
    all_files: list[Path],
    collection,
    embedding_fn,
    cfg,
    options: IngestCollectionOptions,
) -> tuple[IngestRunStats, str, bool, float]:
    emit_progress = options.emit_progress
    emit_progress("collection", 2, _PROGRESS_TOTAL)
    log_step3_incremental(cfg, len(all_files), project_id=options.project_id)
    ingested_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    emit_progress("parse", 3, _PROGRESS_TOTAL)
    log_step4_chunking(cfg)
    stats = run_staged_file_ingest(
        all_files,
        collection,
        embedding_fn,
        ingested_at=ingested_at,
        on_progress=emit_progress,
        project_id=options.project_id,
        clean_first=options.clean_first,
        staging_roots=options.roots,
        cancel_token=options.cancel_token,
        dry_run=options.dry_run,
        on_note=options.emit_note,
        ingest_source=options.ingest_source,
    )
    _sweep_stale_sources(
        collection,
        all_files=all_files,
        roots=options.roots,
        effective_sweep=options.effective_sweep,
        dry_run=options.dry_run,
        project_id=options.project_id,
        stats=stats,
    )
    if stats.added == 0 and stats.deleted == 0:
        log.info("      No chunk adds or deletes (all staged content unchanged).")
    log_step5_summary(stats.added, stats.deleted, collection, dry_run=options.dry_run)
    bm25_ready = False
    bm25_ms = 0.0
    if not options.dry_run:
        emit_progress("bm25", 4, _PROGRESS_TOTAL)
        chroma_col, bm25_store = _resolve_bm25_sources(collection, options.dense_store)
        bm25_ready, bm25_ms = _run_bm25_rebuild(
            chroma_col, stats, clean_first=options.clean_first, cfg=cfg, dense_store=bm25_store,
        )
    emit_progress("done", _PROGRESS_TOTAL, _PROGRESS_TOTAL)
    if not options.dry_run:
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
        log.info("      Quarantined chunks (content safety): %d", stats.quarantined)
    if stats.dropped:
        log.info("      Dropped chunks (below min-char threshold): %d", stats.dropped)
    return stats, ingested_at, bm25_ready, bm25_ms


def _assert_ingest_dimension_compatible(
    collection,
    dense_store,
    cfg,
    *,
    clean_first: bool,
    dry_run: bool,
) -> None:
    if clean_first or dry_run:
        return
    from local_rag.ingest.dimension_guard import (
        assert_dense_store_dimension_compatible,
        assert_embedding_dimension_compatible,
    )
    from local_rag.index.embedding_functions import ProviderBackedEmbeddingFunction
    from local_rag.providers.factory import build_embedding_provider_for_model

    model_id = cfg.models.embedding_model
    query_fn = ProviderBackedEmbeddingFunction(
        model_id, build_embedding_provider_for_model(model_id), is_query=True
    )
    if collection is not None and collection.count() > 0:
        assert_embedding_dimension_compatible(collection, query_fn)
        return
    if dense_store is not None and dense_store.count(org_id=require_active_ingest_org_id()) > 0:
        assert_dense_store_dimension_compatible(dense_store)


def _build_success_ingest_result(
    *,
    stats: IngestRunStats,
    setup_errors: list[str],
    started: float,
    bm25_ready: bool,
    bm25_ms: float,
    dry_run: bool,
    org_id: str | None,
    project_id: str | None,
) -> IngestResult:
    index_consistent = (
        len(setup_errors) == 0
        and len(stats.errors) == 0
        and bm25_ready
    )
    return IngestResult(
        added=stats.added,
        deleted=stats.deleted,
        unchanged=stats.unchanged,
        quarantined=stats.quarantined,
        dropped=stats.dropped,
        errors=setup_errors + stats.errors,
        elapsed_ms=(time.perf_counter() - started) * 1000.0,
        bm25_ready=bm25_ready,
        bm25_rebuild_ms=bm25_ms,
        index_consistent=index_consistent,
        dry_run=dry_run,
        org_id=org_id,
        project_id=project_id,
        failed_files=list(stats.failed_files),
        failed_file_count=len(stats.failed_files),
        total_files=stats.total_files,
        file_outcomes=list(stats.file_outcomes),
        completed_paths=list(stats.completed_paths),
    )


def execute_ingest_pipeline(
    pipeline: IngestPipelineOptions,
    *,
    embedding_fn,
    cfg,
    emit_progress: Callable[[str, int, int], None],
    emit_note: Callable[[str], None] | None = None,
) -> IngestResult:
    """Open collection, ingest staged files, rebuild BM25; handle cancel/rollback."""
    from local_rag.org.context import get_active_org_id
    from local_rag.org.isolation import OrgIsolationError

    org_id = get_active_org_id()
    if pipeline.clean_first and not pipeline.dry_run and not pipeline.project_id:
        raise OrgIsolationError("project_id is required when clean_first=True")
    allow_unscoped_backend = pipeline.project_id is None
    backend = resolve_ingest_backend_name(allow_unscoped=allow_unscoped_backend)
    clean_guard = None
    collection = None
    dense_store = None
    ingest_target = None
    stats = IngestRunStats()
    collection_options = IngestCollectionOptions(
        clean_first=pipeline.clean_first,
        dry_run=pipeline.dry_run,
        effective_sweep=pipeline.effective_sweep,
        project_id=pipeline.project_id,
        roots=pipeline.roots,
        cancel_token=pipeline.cancel_token,
        emit_progress=emit_progress,
        emit_note=emit_note,
        dense_store=None,
        ingest_source=pipeline.ingest_source,
    )
    try:
        collection, clean_guard, dense_store = open_ingest_collection(
            clean_first=pipeline.clean_first and not pipeline.dry_run,
            embedding_fn=embedding_fn,
            dry_run=pipeline.dry_run,
            backend=backend,
            allow_unscoped=allow_unscoped_backend,
        )
        ingest_target = collection if collection is not None else dense_store
        collection_options.dense_store = dense_store
        _assert_ingest_dimension_compatible(
            collection,
            dense_store,
            cfg,
            clean_first=pipeline.clean_first,
            dry_run=pipeline.dry_run,
        )
        if pipeline.clean_first and pipeline.project_id and not pipeline.dry_run:
            save_file_hashes(pipeline.project_id, {}, org_id=require_active_ingest_org_id())
        stats, _ingested_at, bm25_ready, bm25_ms = _ingest_into_collection(
            all_files=pipeline.all_files,
            collection=ingest_target,
            embedding_fn=embedding_fn,
            cfg=cfg,
            options=collection_options,
        )
        if clean_guard is not None:
            clean_guard.discard_backup()
        return _build_success_ingest_result(
            stats=stats,
            setup_errors=pipeline.setup_errors,
            started=pipeline.started,
            bm25_ready=bm25_ready,
            bm25_ms=bm25_ms,
            dry_run=pipeline.dry_run,
            org_id=org_id,
            project_id=pipeline.project_id,
        )
    except IngestCancelled:
        return _cancelled_ingest_result(
            setup_errors=pipeline.setup_errors,
            stats=stats,
            started=pipeline.started,
            dry_run=pipeline.dry_run,
            clean_guard=clean_guard,
            collection=ingest_target,
            dense_store=dense_store,
            clean_first=pipeline.clean_first,
            cfg=cfg,
            emit_progress=emit_progress,
            project_id=pipeline.project_id,
            org_id=org_id,
        )
    except IngestPaused:
        return _paused_ingest_result(
            setup_errors=pipeline.setup_errors,
            stats=stats,
            started=pipeline.started,
            dry_run=pipeline.dry_run,
            clean_guard=clean_guard,
            collection=ingest_target,
            dense_store=dense_store,
            clean_first=pipeline.clean_first,
            cfg=cfg,
            emit_progress=emit_progress,
            all_files=pipeline.all_files,
            project_id=pipeline.project_id,
            org_id=org_id,
        )
    except Exception:
        if clean_guard is not None:
            clean_guard.rollback(embedding_fn)
        raise
