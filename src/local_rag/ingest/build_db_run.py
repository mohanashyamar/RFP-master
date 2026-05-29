"""File-ingest execution helpers for build_database."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Callable

from local_rag.ingest.chunking import file_hash
from local_rag.ingest.chroma_persist import ingest_parsed_file
from local_rag.ingest.file_state import FileHashTracker
from local_rag.ingest.cancel import IngestCancelToken
from local_rag.ingest.limits import check_file_size_limit
from local_rag.ingest.source_key import ingest_source_key
from local_rag.ingest.worker import init_worker_config, parse_file_in_worker
from local_rag.logger import log


def _file_has_indexed_chunks(collection, source_key: str) -> bool:
    """True when Chroma already has at least one chunk for this source key."""
    from local_rag.ingest.incremental import existing_chunks_for_source

    ids, _ = existing_chunks_for_source(collection, source_key)
    return bool(ids)


class IngestRunStats:
    """Mutable counters collected while ingesting staged files."""

    def __init__(self) -> None:
        self.added = 0
        self.deleted = 0
        self.unchanged = 0
        self.quarantined = 0
        self.errors: list[str] = []
        self.added_chunk_ids: list[str] = []
        self.deleted_chunk_ids: list[str] = []


def _ingest_parsed(
    stats: IngestRunStats,
    collection,
    embedding_fn,
    filepath: Path,
    parsed_chunks: list[dict],
    *,
    ingested_at: str,
    staging_roots: list[Path] | None,
    hash_tracker: FileHashTracker,
    cancel_token: IngestCancelToken | None,
    dry_run: bool,
) -> None:
    cancel_check = cancel_token.as_check() if cancel_token is not None else None
    added, deleted, unchanged, new_ids, removed_ids, file_errors = ingest_parsed_file(
        collection,
        embedding_fn,
        filepath,
        parsed_chunks,
        ingested_at=ingested_at,
        staging_roots=staging_roots,
        cancel_check=cancel_check,
        dry_run=dry_run,
    )
    stats.added += added
    stats.deleted += deleted
    stats.unchanged += unchanged
    stats.added_chunk_ids.extend(new_ids)
    stats.deleted_chunk_ids.extend(removed_ids)
    stats.errors.extend(file_errors)
    if file_errors:
        return
    if dry_run:
        return
    source_key = ingest_source_key(filepath, staging_roots=staging_roots)
    hash_tracker.record(source_key, file_hash(filepath))


def _emit_ingest_note(on_note: Callable[[str], None] | None, message: str) -> None:
    log.info("      %s", message)
    if on_note is not None:
        on_note(message)


def _ingest_single_file(
    stats: IngestRunStats,
    collection,
    embedding_fn,
    filepath: Path,
    *,
    ingested_at: str,
    hash_tracker: FileHashTracker,
    clean_first: bool,
    staging_roots: list[Path] | None,
    cancel_token: IngestCancelToken | None,
    dry_run: bool,
    on_note: Callable[[str], None] | None = None,
) -> None:
    size_err = check_file_size_limit(filepath)
    if size_err:
        stats.errors.append(size_err)
        return
    source_key = ingest_source_key(filepath, staging_roots=staging_roots)
    digest = file_hash(filepath)
    if hash_tracker.should_skip(source_key, digest, clean_first=clean_first):
        if _file_has_indexed_chunks(collection, source_key):
            stats.unchanged += 1
            _emit_ingest_note(on_note, f"{source_key}: unchanged (skipped — already in index)")
            return
        _emit_ingest_note(on_note, f"{source_key}: re-indexing (ingest_state present but index empty)")
    try:
        from local_rag.ingest.chunking import parse_file_chunks_with_quarantine
        parsed, q_count = parse_file_chunks_with_quarantine(str(filepath))
        stats.quarantined += q_count
        _ingest_parsed(
            stats,
            collection,
            embedding_fn,
            filepath,
            parsed,
            ingested_at=ingested_at,
            staging_roots=staging_roots,
            hash_tracker=hash_tracker,
            cancel_token=cancel_token,
            dry_run=dry_run,
        )
    except Exception as exc:
        message = f"{source_key}: {exc}"
        log.error(f"  Failed for {message}")
        stats.errors.append(message)


def _ingest_worker_result(
    stats: IngestRunStats,
    collection,
    embedding_fn,
    filepath: Path,
    parsed_chunks: list[dict],
    q_count: int,
    *,
    ingested_at: str,
    staging_roots: list[Path] | None,
    hash_tracker: FileHashTracker,
    cancel_token: IngestCancelToken | None,
    dry_run: bool,
) -> None:
    stats.quarantined += q_count
    source_key = ingest_source_key(filepath, staging_roots=staging_roots)
    try:
        _ingest_parsed(
            stats,
            collection,
            embedding_fn,
            filepath,
            parsed_chunks,
            ingested_at=ingested_at,
            staging_roots=staging_roots,
            hash_tracker=hash_tracker,
            cancel_token=cancel_token,
            dry_run=dry_run,
        )
    except Exception as exc:
        message = f"{source_key}: {exc}"
        log.error(f"  Ingest failed for {message}")
        stats.errors.append(message)


def _run_staged_file_ingest_sequential(
    stats: IngestRunStats,
    all_files: list[Path],
    total_files: int,
    collection,
    embedding_fn,
    *,
    ingested_at: str,
    hash_tracker: FileHashTracker,
    clean_first: bool,
    staging_roots: list[Path] | None,
    cancel_token: IngestCancelToken | None,
    dry_run: bool,
    on_progress: Callable[[str, int, int], None] | None,
    on_note: Callable[[str], None] | None,
) -> None:
    for file_idx, filepath in enumerate(all_files, start=1):
        if cancel_token is not None:
            cancel_token.check_between_files()
        if on_progress is not None:
            on_progress("ingest_file", file_idx, total_files)
        _ingest_single_file(
            stats,
            collection,
            embedding_fn,
            filepath,
            ingested_at=ingested_at,
            hash_tracker=hash_tracker,
            clean_first=clean_first,
            staging_roots=staging_roots,
            cancel_token=cancel_token,
            dry_run=dry_run,
            on_note=on_note,
        )


def _collect_staged_parse_queue(
    stats: IngestRunStats,
    all_files: list[Path],
    collection,
    hash_tracker: FileHashTracker,
    *,
    clean_first: bool,
    staging_roots: list[Path] | None,
    on_note: Callable[[str], None] | None,
) -> list[Path]:
    to_parse: list[Path] = []
    for filepath in all_files:
        size_err = check_file_size_limit(filepath)
        if size_err:
            stats.errors.append(size_err)
            continue
        source_key = ingest_source_key(filepath, staging_roots=staging_roots)
        digest = file_hash(filepath)
        if hash_tracker.should_skip(source_key, digest, clean_first=clean_first):
            if _file_has_indexed_chunks(collection, source_key):
                stats.unchanged += 1
                _emit_ingest_note(on_note, f"{source_key}: unchanged (skipped — already in index)")
                continue
            _emit_ingest_note(on_note, f"{source_key}: re-indexing (ingest_state present but index empty)")
        to_parse.append(filepath)
    return to_parse


def _run_staged_parse_pool(
    stats: IngestRunStats,
    to_parse: list[Path],
    file_by_path: dict[str, Path],
    total_files: int,
    worker_count: int,
    collection,
    embedding_fn,
    *,
    ingested_at: str,
    staging_roots: list[Path] | None,
    hash_tracker: FileHashTracker,
    cancel_token: IngestCancelToken | None,
    dry_run: bool,
    on_progress: Callable[[str, int, int], None] | None,
) -> None:
    from local_rag.core.config_builder import config_to_worker_dict
    from local_rag.ingest.parsers.dispatch import ensure_parsers_loaded

    ensure_parsers_loaded()
    worker_config = config_to_worker_dict()
    executor = ProcessPoolExecutor(
        max_workers=worker_count,
        initializer=init_worker_config,
        initargs=(worker_config,),
    )
    try:
        futures = {
            executor.submit(parse_file_in_worker, str(path)): str(path)
            for path in to_parse
        }
        completed_files = 0
        for future in as_completed(futures):
            if cancel_token is not None:
                cancel_token.check_between_files()
            file_path = futures[future]
            filepath = file_by_path[file_path]
            completed_files += 1
            if on_progress is not None:
                on_progress("ingest_file", completed_files, total_files)
            try:
                parsed_chunks, q_count = future.result()
            except Exception as worker_error:
                source_key = ingest_source_key(filepath, staging_roots=staging_roots)
                message = f"{source_key}: {worker_error}"
                log.error(f"  Worker failed for {message}")
                stats.errors.append(message)
                continue
            _ingest_worker_result(
                stats,
                collection,
                embedding_fn,
                filepath,
                parsed_chunks,
                q_count,
                ingested_at=ingested_at,
                staging_roots=staging_roots,
                hash_tracker=hash_tracker,
                cancel_token=cancel_token,
                dry_run=dry_run,
            )
    except Exception:
        executor.shutdown(wait=False, cancel_futures=True)
        raise
    else:
        executor.shutdown(wait=True, cancel_futures=False)


def run_staged_file_ingest(
    all_files: list[Path],
    collection,
    embedding_fn,
    *,
    ingested_at: str,
    on_progress: Callable[[str, int, int], None] | None = None,
    on_note: Callable[[str], None] | None = None,
    project_id: str | None = None,
    clean_first: bool = False,
    staging_roots: list[Path] | None = None,
    cancel_token: IngestCancelToken | None = None,
    dry_run: bool = False,
) -> IngestRunStats:
    stats = IngestRunStats()
    total_files = len(all_files)
    from local_rag.runtime_config.access import active_rag_config

    hash_tracker = FileHashTracker(project_id)
    worker_count = min(total_files, active_rag_config().ingest.parse_workers)
    file_by_path = {str(path): path for path in all_files}

    try:
        if worker_count <= 1:
            _run_staged_file_ingest_sequential(
                stats,
                all_files,
                total_files,
                collection,
                embedding_fn,
                ingested_at=ingested_at,
                hash_tracker=hash_tracker,
                clean_first=clean_first,
                staging_roots=staging_roots,
                cancel_token=cancel_token,
                dry_run=dry_run,
                on_progress=on_progress,
                on_note=on_note,
            )
            return stats

        to_parse = _collect_staged_parse_queue(
            stats,
            all_files,
            collection,
            hash_tracker,
            clean_first=clean_first,
            staging_roots=staging_roots,
            on_note=on_note,
        )
        _run_staged_parse_pool(
            stats,
            to_parse,
            file_by_path,
            total_files,
            worker_count,
            collection,
            embedding_fn,
            ingested_at=ingested_at,
            staging_roots=staging_roots,
            hash_tracker=hash_tracker,
            cancel_token=cancel_token,
            dry_run=dry_run,
            on_progress=on_progress,
        )
        return stats
    finally:
        if not dry_run:
            hash_tracker.flush()
