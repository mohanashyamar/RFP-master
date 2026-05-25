"""
build_db.py
-----------
Document ingestion orchestrator: parse → chunk → embed → persist (ChromaDB + BM25).

Primary call path: build_database(files=[...], clean_first=False, formats=[...])
CLI/subprocess fallback: when files=None, reads INGEST_FILES / INGEST_CLEAN_FIRST /
  INGEST_FORMATS env vars (legacy subprocess invocation from IngestPipeline).
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from local_rag.ingest.bm25_rebuild import rebuild_bm25
from local_rag.ingest.build_db_helpers import collect_source_files, empty_ingest_result, log_ingest_banner
from local_rag.ingest.build_db_run import run_staged_file_ingest
from local_rag.ingest.chunking import parse_file_chunks_with_quarantine, process_file_chunks
from local_rag.ingest.chroma_persist import open_chroma_collection
from local_rag.ingest.parse_files import parse_file  # noqa: F401 — test patch target
from local_rag.ingest.types import IngestResult
from local_rag.inference.hf_offline import configure_hf_offline
from local_rag.logger import log
from local_rag.vectorstore import bump_kb_revision_marker

configure_hf_offline()

# Re-export for tests and legacy imports
_parse_file_chunks_with_quarantine = parse_file_chunks_with_quarantine
_process_file_chunks = process_file_chunks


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


def build_database(
    files: list[str] | None = None,
    *,
    clean_first: bool = False,
    formats: list[str] | None = None,
    ctx: object | None = None,
    on_progress: Callable[[str, int, int], None] | None = None,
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
    if ctx is not None:
        from local_rag.core.config_builder import activate_context_config
        activate_context_config(ctx)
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
        )

    log_ingest_banner(clean_first=clean_first, allowed_exts=allowed_exts)
    all_files = collect_source_files(file_paths, allowed_exts)
    log.info(f"  Source           : staging uploads ({len(all_files)} file(s))")

    if not all_files:
        log.warning("No matching files found to ingest.")
        return empty_ingest_result(elapsed_ms=(time.perf_counter() - started) * 1000.0)

    log.info(f"Found {len(all_files)} file(s) to consider.")

    _emit_progress("load_model", 0, 5)
    log.info("[1/5] Loading embedding model…")
    from local_rag.index.embedding_functions import ChromaEmbeddingFunction
    from local_rag.runtime_config.access import active_rag_config

    cfg = active_rag_config()
    embedding_fn = ChromaEmbeddingFunction(cfg.models.embedding_model, is_query=False)

    collection = open_chroma_collection(clean_first=clean_first, embedding_fn=embedding_fn)

    _emit_progress("collection", 2, 5)
    log.info(f"[3/5] Incremental ingest for {len(all_files)} staged file(s)…")
    ingested_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    _emit_progress("parse", 3, 5)
    log.info("[4/5] Parsing and chunking…")
    stats = run_staged_file_ingest(
        all_files,
        collection,
        embedding_fn,
        ingested_at=ingested_at,
        on_progress=_emit_progress,
    )

    if stats.added == 0 and stats.deleted == 0:
        log.info("      No chunk adds or deletes (all staged content unchanged).")

    log.info(f"[5/5] Incremental summary: +{stats.added} chunks, -{stats.deleted} stale")
    total = collection.count()
    log.info(f"      Collection now has {total} total chunks.")

    _emit_progress("bm25", 4, 5)
    rebuild_bm25(collection)
    _emit_progress("done", 5, 5)

    log.info("")
    log.info("=" * 60)
    log.info(f"  [DONE]  +{stats.added} chunks  |  {total} total")
    log.info(f"  Database   : {cfg.active_vector_db_path()}")
    log.info(f"  Ingested at: {ingested_at}")
    log.info("=" * 60)
    bump_kb_revision_marker()
    if stats.quarantined:
        log.info(f"      Quarantined chunks (content safety): {stats.quarantined}")
    return IngestResult(
        added=stats.added,
        deleted=stats.deleted,
        unchanged=stats.unchanged,
        quarantined=stats.quarantined,
        errors=stats.errors,
        elapsed_ms=(time.perf_counter() - started) * 1000.0,
    )


if __name__ == "__main__":
    build_database()
