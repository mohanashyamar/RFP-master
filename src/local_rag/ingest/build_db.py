"""
build_db.py
-----------
Document ingestion orchestrator: parse → chunk → embed → persist (ChromaDB + BM25).
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from local_rag.ingest.bm25_rebuild import rebuild_bm25_after_ingest
from local_rag.ingest.cancel import CANCELLED_ERROR, IngestCancelToken
from local_rag.ingest.errors import IngestCancelled
from local_rag.ingest.build_db_run import IngestRunStats, run_staged_file_ingest
from local_rag.ingest.build_db_helpers import (
    collect_source_files_with_skips,
    log_ingest_banner,
)
from local_rag.ingest.chunking import parse_file_chunks_with_quarantine, process_file_chunks
from local_rag.ingest.chroma_persist import open_chroma_collection
from local_rag.ingest.file_state import FileHashTracker, save_file_hashes
from local_rag.ingest.pipeline_scope import resolve_ingest_project_id
from local_rag.ingest.source_key import ingest_source_key
from local_rag.ingest.sweep import sweep_removed_sources
from local_rag.ingest.parse_files import parse_file  # noqa: F401 — test patch target
from local_rag.ingest.types import IngestResult
from local_rag.inference.hf_offline import configure_hf_offline
from local_rag.logger import log
from local_rag.vectorstore import bump_kb_revision_marker

configure_hf_offline()

_parse_file_chunks_with_quarantine = parse_file_chunks_with_quarantine
_process_file_chunks = process_file_chunks

_PROGRESS_TOTAL = 5


def _resolve_ingest_options(
    files: list[str] | None,
    *,
    clean_first: bool,
    formats: list[str] | None,
) -> tuple[list[str], bool, set[str] | None, list[str]]:
    errors: list[str] = []
    if files is not None:
        file_paths = [str(Path(p).resolve()) for p in files if str(p).strip()]
    else:
        files_env = os.getenv("INGEST_FILES", "").strip()
        if not files_env:
            errors.append("INGEST_FILES is required when no files argument is passed.")
            return [], clean_first, None, errors
        file_paths = [str(Path(p.strip()).resolve()) for p in files_env.split(",") if p.strip()]
        if os.getenv("INGEST_CLEAN_FIRST", "false").lower() == "true":
            clean_first = True
        formats_env = os.getenv("INGEST_FORMATS", "").strip()
        if formats_env and formats is None:
            formats = [e.strip() for e in formats_env.split(",") if e.strip()]
    allowed_exts = (
        {f".{e.strip().lstrip('.')}" for e in formats if e.strip()}
        if formats
        else None
    )
    return file_paths, clean_first, allowed_exts, errors


def _run_bm25_rebuild(
    collection,
    stats: IngestRunStats,
    *,
    clean_first: bool,
    cfg,
) -> tuple[bool, float]:
    return rebuild_bm25_after_ingest(
        collection,
        clean_first=clean_first,
        added_chunk_ids=stats.added_chunk_ids,
        deleted_chunk_ids=stats.deleted_chunk_ids,
        db_path=cfg.active_vector_db_path(),
    )


def _maybe_activate_context(ctx: object | None, *, config_already_active: bool) -> None:
    if ctx is None or config_already_active:
        return
    from local_rag.core.config_builder import activate_context_config
    activate_context_config(ctx)


def build_database(
    files: list[str] | None = None,
    *,
    clean_first: bool = False,
    formats: list[str] | None = None,
    ctx: object | None = None,
    on_progress: Callable[[str, int, int], None] | None = None,
    sweep_removed_sources_flag: bool = False,
    staging_roots: list[Path] | None = None,
    cancel_token: IngestCancelToken | None = None,
    dry_run: bool = False,
    config_already_active: bool = False,
) -> IngestResult:
    started = time.perf_counter()

    def _emit_progress(phase: str, completed: int, total: int) -> None:
        if on_progress is not None:
            on_progress(phase, completed, total)

    file_paths, clean_first, allowed_exts, setup_errors = _resolve_ingest_options(
        files,
        clean_first=clean_first,
        formats=formats,
    )
    _maybe_activate_context(ctx, config_already_active=config_already_active)

    import os

    from local_rag.ingest.pipeline_scope import resolve_ingest_project_id
    from local_rag.org.context import get_active_org_id, set_active_org_id
    from local_rag.org.isolation import require_org_for_ingest

    ingest_project_id = resolve_ingest_project_id(ctx)
    bench_ingest = os.environ.get("RFP_BENCH_INGEST", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )
    if not bench_ingest:
        org_id = require_org_for_ingest(ingest_project_id)
        if get_active_org_id() is None:
            set_active_org_id(org_id)

    from local_rag.security.manifest_policy import enforce_manifest_db_encryption
    manifest = getattr(ctx, "manifest", None) if ctx is not None else None
    enforce_manifest_db_encryption(manifest)
    if setup_errors:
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

    effective_sweep = sweep_removed_sources_flag or clean_first
    log_ingest_banner(clean_first=clean_first, allowed_exts=allowed_exts)
    all_files, skipped_paths = collect_source_files_with_skips(file_paths, allowed_exts)
    setup_errors.extend(skipped_paths)
    log.info(f"  Source           : staging uploads ({len(all_files)} file(s))")
    project_id = resolve_ingest_project_id(ctx)  # type: ignore[arg-type]
    roots = staging_roots

    if not all_files:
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

    log.info(f"Found {len(all_files)} file(s) to consider.")
    if dry_run:
        log.info("Dry-run mode: no Chroma or BM25 writes will be committed.")

    _emit_progress("load_model", 0, _PROGRESS_TOTAL)
    log.info("[1/5] Loading embedding model…")
    from local_rag.index.embedding_functions import ChromaEmbeddingFunction
    from local_rag.runtime_config.access import active_rag_config

    cfg = active_rag_config()
    embedding_fn = ChromaEmbeddingFunction(cfg.models.embedding_model, is_query=False)

    clean_guard = None
    collection = None
    stats = IngestRunStats()
    index_consistent = True
    bm25_ready = False
    bm25_ms = 0.0
    hash_tracker: FileHashTracker | None = None
    try:
        collection, clean_guard = open_chroma_collection(
            clean_first=clean_first and not dry_run,
            embedding_fn=embedding_fn,
            dry_run=dry_run,
        )
        if not clean_first and not dry_run and collection.count() > 0:
            from local_rag.ingest.dimension_guard import assert_embedding_dimension_compatible
            query_fn = ChromaEmbeddingFunction(cfg.models.embedding_model, is_query=True)
            assert_embedding_dimension_compatible(collection, query_fn)

        if clean_first and project_id and not dry_run:
            save_file_hashes(project_id, {})

        _emit_progress("collection", 2, _PROGRESS_TOTAL)
        log.info(f"[3/5] Incremental ingest for {len(all_files)} staged file(s)…")
        ingested_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        _emit_progress("parse", 3, _PROGRESS_TOTAL)
        log.info("[4/5] Parsing and chunking…")
        stats = run_staged_file_ingest(
            all_files,
            collection,
            embedding_fn,
            ingested_at=ingested_at,
            on_progress=_emit_progress,
            project_id=project_id,
            clean_first=clean_first,
            staging_roots=roots,
            cancel_token=cancel_token,
            dry_run=dry_run,
        )

        active_keys = {ingest_source_key(path, staging_roots=roots) for path in all_files}
        if effective_sweep and not dry_run:
            swept, swept_ids, swept_sources = sweep_removed_sources(collection, active_keys)
            stats.deleted += swept
            stats.deleted_chunk_ids.extend(swept_ids)
            if project_id and swept_sources:
                hash_tracker = FileHashTracker(project_id)
                hash_tracker.remove_keys(swept_sources)
                hash_tracker.flush()

        if stats.added == 0 and stats.deleted == 0:
            log.info("      No chunk adds or deletes (all staged content unchanged).")

        log.info(f"[5/5] Incremental summary: +{stats.added} chunks, -{stats.deleted} stale")
        if not dry_run:
            total = collection.count()
            log.info(f"      Collection now has {total} total chunks.")

        if not dry_run:
            _emit_progress("bm25", 4, _PROGRESS_TOTAL)
            bm25_ready, bm25_ms = _run_bm25_rebuild(
                collection, stats, clean_first=clean_first, cfg=cfg,
            )
        _emit_progress("done", _PROGRESS_TOTAL, _PROGRESS_TOTAL)

        if not dry_run:
            log.info("")
            log.info("=" * 60)
            log.info(f"  [DONE]  +{stats.added} chunks  |  {collection.count()} total")
            log.info(f"  Database   : {cfg.active_vector_db_path()}")
            log.info(f"  Ingested at: {ingested_at}")
            log.info("=" * 60)
            bump_kb_revision_marker()
        if stats.quarantined:
            log.info(f"      Quarantined chunks (content safety): {stats.quarantined}")
        if clean_guard is not None:
            clean_guard.discard_backup()
        all_errors = setup_errors + stats.errors
        return IngestResult(
            added=stats.added,
            deleted=stats.deleted,
            unchanged=stats.unchanged,
            quarantined=stats.quarantined,
            errors=all_errors,
            elapsed_ms=(time.perf_counter() - started) * 1000.0,
            bm25_ready=bm25_ready,
            bm25_rebuild_ms=bm25_ms,
            index_consistent=index_consistent,
            dry_run=dry_run,
        )
    except IngestCancelled:
        all_errors = setup_errors + stats.errors + [CANCELLED_ERROR]
        elapsed = (time.perf_counter() - started) * 1000.0
        if clean_guard is not None:
            clean_guard.discard_backup()
        if not dry_run and collection is not None:
            try:
                bm25_ready, bm25_ms = _run_bm25_rebuild(
                    collection, stats, clean_first=clean_first, cfg=cfg,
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
        else:
            index_consistent = True
        _emit_progress("cancelled", _PROGRESS_TOTAL, _PROGRESS_TOTAL)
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
    except Exception:
        if clean_guard is not None:
            clean_guard.rollback(embedding_fn)
        raise


if __name__ == "__main__":
    build_database()
