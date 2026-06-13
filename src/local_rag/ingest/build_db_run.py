"""File-ingest execution helpers for build_database."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Callable

from local_rag.ingest.chunking import file_hash
from local_rag.ingest.chroma_persist import ingest_parsed_file
from local_rag.ingest.file_state import FileHashTracker
from local_rag.ingest.org_context import require_active_ingest_org_id
from local_rag.ingest.cancel import CANCELLED_ERROR, IngestCancelToken
from local_rag.ingest.limits import check_file_size_limit
from local_rag.ingest.source_key import ingest_source_key
from local_rag.ingest.worker import init_worker_config, parse_file_in_worker
from local_rag.logger import log


def _file_has_indexed_chunks(
    collection,
    source_key: str,
    *,
    org_id: str | None = None,
    project_id: str | None = None,
) -> bool:
    """True when the index already has at least one scoped chunk for this source key."""
    from local_rag.ingest.incremental import existing_chunks_for_source

    ids, _ = existing_chunks_for_source(
        collection,
        source_key,
        org_id=org_id,
        project_id=project_id,
    )
    return bool(ids)


def _unchanged_skip_note(source_key: str, hash_tracker: FileHashTracker) -> str:
    if hash_tracker.org_id:
        return (
            f"{source_key}: unchanged for org {hash_tracker.org_id} "
            "(skipped — already in index)"
        )
    return f"{source_key}: unchanged (skipped — already in index)"


class IngestRunStats:
    """Mutable counters collected while ingesting staged files."""

    def __init__(self) -> None:
        self.added = 0
        self.deleted = 0
        self.unchanged = 0
        self.quarantined = 0
        self.dropped = 0
        self.errors: list[str] = []
        self.added_chunk_ids: list[str] = []
        self.deleted_chunk_ids: list[str] = []
        self.failed_files: list[str] = []
        self.total_files: int = 0
        self.completed_paths: list[str] = []
        self.file_outcomes: list[dict] = []


def _record_file_outcome(
    stats: IngestRunStats,
    *,
    path: str,
    status: str,
    error: str | None = None,
) -> None:
    entry: dict = {"path": path, "status": status}
    if error:
        entry["error"] = error
    stats.file_outcomes.append(entry)
    if status in {"ok", "skipped"} and path not in stats.completed_paths:
        stats.completed_paths.append(path)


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
    scope_fields: dict | None = None,
    project_id: str | None = None,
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
        scope_fields=scope_fields,
        project_id=project_id,
    )
    stats.added += added
    stats.deleted += deleted
    stats.unchanged += unchanged
    stats.added_chunk_ids.extend(new_ids)
    stats.deleted_chunk_ids.extend(removed_ids)
    stats.errors.extend(file_errors)
    if added > 0 or deleted > 0:
        from local_rag.telemetry.metrics import record_ingest_chunk_delta

        record_ingest_chunk_delta(added=added, deleted=deleted)
    if file_errors:
        return
    if dry_run:
        return
    source_key = ingest_source_key(
        filepath,
        staging_roots=staging_roots,
        project_id=project_id or hash_tracker.project_id,
    )
    digest = file_hash(filepath)
    if added == 0 and unchanged == 0:
        if not _file_has_indexed_chunks(
            collection,
            source_key,
            org_id=hash_tracker.org_id,
            project_id=hash_tracker.project_id,
        ):
            log.warning(
                "%s: parsed to zero indexed chunks — not recording ingest_state hash",
                source_key,
            )
            return
    hash_tracker.record(source_key, digest)
    if hash_tracker.org_id and hash_tracker.project_id:
        from local_rag.db.ingest_document_store import register_ingested_document

        register_ingested_document(
            hash_tracker.org_id,
            hash_tracker.project_id,
            source_key,
            digest,
        )


def _emit_ingest_note(on_note: Callable[[str], None] | None, message: str) -> None:
    log.info("      %s", message)
    if on_note is not None:
        on_note(message)


def _reconcile_doc_hash_rename(
    collection,
    source_key: str,
    digest: str,
    hash_tracker: FileHashTracker,
    stats: IngestRunStats,
    *,
    embedding_fn,
    dry_run: bool,
    on_note: Callable[[str], None] | None,
) -> None:
    from local_rag.ingest.doc_hash_reconcile import reconcile_doc_hash_rename

    reconcile_doc_hash_rename(
        collection,
        source_key,
        digest,
        hash_tracker,
        stats,
        embedding_fn=embedding_fn,
        dry_run=dry_run,
        on_note=on_note,
    )


def _parse_timeout_seconds() -> float:
    import os

    raw = os.getenv("INGEST_PARSE_TIMEOUT_SECONDS", "0").strip()
    if not raw:
        return 0.0
    try:
        return max(0.0, float(raw))
    except ValueError:
        return 0.0


def _parse_cancellable(
    filepath_str: str,
    ingest_source: str,
    cancel_token: IngestCancelToken | None,
) -> tuple[list[dict], int, int]:
    """Parse a file while respecting the cancel token.

    When a cancel token is present the parse runs in a daemon thread so the
    main thread can escape within ~250 ms of a cancellation request even if
    the underlying parser (MarkItDown, pdfplumber, pandas) has no interruption
    mechanism.  The daemon thread finishes in the background; it won't block
    process exit.
    """
    from local_rag.ingest.chunking import parse_file_chunks_with_quarantine

    parse_timeout = _parse_timeout_seconds()
    if cancel_token is None and parse_timeout <= 0:
        return parse_file_chunks_with_quarantine(filepath_str, ingest_source=ingest_source)

    import threading
    import time
    from local_rag.ingest.errors import IngestCancelled

    result: list = []
    error: list = []

    def _worker() -> None:
        try:
            result.append(
                parse_file_chunks_with_quarantine(filepath_str, ingest_source=ingest_source)
            )
        except Exception as exc:  # noqa: BLE001
            error.append(exc)

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()
    started = time.monotonic()
    while thread.is_alive():
        thread.join(timeout=0.25)
        if parse_timeout > 0 and (time.monotonic() - started) > parse_timeout:
            raise TimeoutError(
                f"Parse timeout exceeded ({parse_timeout:.0f}s): {filepath_str}",
            )
        if cancel_token is not None and cancel_token.is_cancelled():
            raise IngestCancelled(CANCELLED_ERROR)
    if error:
        raise error[0]
    return result[0]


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
    ingest_source: str = "api:ingest",
    scope_fields: dict | None = None,
) -> None:
    file_path = str(filepath)
    size_err = check_file_size_limit(filepath)
    if size_err:
        stats.errors.append(size_err)
        stats.failed_files.append(str(filepath.name))
        _record_file_outcome(stats, path=file_path, status="failed", error=size_err)
        return
    source_key = ingest_source_key(
        filepath,
        staging_roots=staging_roots,
        project_id=hash_tracker.project_id,
    )
    digest = file_hash(filepath)
    if hash_tracker.should_skip(source_key, digest, clean_first=clean_first):
        if _file_has_indexed_chunks(
            collection,
            source_key,
            org_id=hash_tracker.org_id,
            project_id=hash_tracker.project_id,
        ):
            stats.unchanged += 1
            _emit_ingest_note(on_note, _unchanged_skip_note(source_key, hash_tracker))
            _record_file_outcome(stats, path=file_path, status="skipped")
            return
        _emit_ingest_note(on_note, f"{source_key}: re-indexing (ingest_state present but index empty)")
    _reconcile_doc_hash_rename(
        collection,
        source_key,
        digest,
        hash_tracker,
        stats,
        embedding_fn=embedding_fn,
        dry_run=dry_run,
        on_note=on_note,
    )
    try:
        from local_rag.ingest.chunking_stream import streaming_chunks_enabled

        if streaming_chunks_enabled():
            from local_rag.ingest.build_db_stream import ingest_file_streaming

            ingest_file_streaming(
                stats,
                collection,
                embedding_fn,
                filepath,
                ingested_at=ingested_at,
                staging_roots=staging_roots,
                hash_tracker=hash_tracker,
                cancel_token=cancel_token,
                dry_run=dry_run,
                scope_fields=scope_fields,
                ingest_source=ingest_source,
            )
            if source_key not in stats.failed_files:
                _record_file_outcome(stats, path=file_path, status="ok")
            return
        parsed, q_count, d_count = _parse_cancellable(
            str(filepath), ingest_source=ingest_source, cancel_token=cancel_token
        )
        stats.quarantined += q_count
        stats.dropped += d_count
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
            scope_fields=scope_fields,
            project_id=hash_tracker.project_id,
        )
        if source_key not in stats.failed_files:
            _record_file_outcome(stats, path=file_path, status="ok")
    except Exception as exc:
        message = f"{source_key}: {exc}"
        log.error("  Failed for %s", message, exc_info=True)
        stats.errors.append(message)
        stats.failed_files.append(source_key)
        hash_tracker.remove_keys({source_key})
        _record_file_outcome(stats, path=file_path, status="failed", error=message)
        from local_rag.telemetry.metrics import record_ingest_parse_failure

        record_ingest_parse_failure()


def _ingest_worker_result(
    stats: IngestRunStats,
    collection,
    embedding_fn,
    filepath: Path,
    parsed_chunks: list[dict],
    q_count: int,
    d_count: int,
    *,
    ingested_at: str,
    staging_roots: list[Path] | None,
    hash_tracker: FileHashTracker,
    cancel_token: IngestCancelToken | None,
    dry_run: bool,
    clean_first: bool,
    on_note: Callable[[str], None] | None = None,
    scope_fields: dict | None = None,
) -> None:
    stats.quarantined += q_count
    stats.dropped += d_count
    file_path = str(filepath)
    source_key = ingest_source_key(
        filepath,
        staging_roots=staging_roots,
        project_id=hash_tracker.project_id,
    )
    digest = file_hash(filepath)
    if hash_tracker.should_skip(source_key, digest, clean_first=clean_first):
        if _file_has_indexed_chunks(
            collection,
            source_key,
            org_id=hash_tracker.org_id,
            project_id=hash_tracker.project_id,
        ):
            stats.unchanged += 1
            _emit_ingest_note(on_note, _unchanged_skip_note(source_key, hash_tracker))
            _record_file_outcome(stats, path=file_path, status="skipped")
            return
        _emit_ingest_note(on_note, f"{source_key}: re-indexing (ingest_state present but index empty)")
    _reconcile_doc_hash_rename(
        collection,
        source_key,
        digest,
        hash_tracker,
        stats,
        embedding_fn=embedding_fn,
        dry_run=dry_run,
        on_note=on_note,
    )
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
            scope_fields=scope_fields,
            project_id=hash_tracker.project_id,
        )
        if source_key not in stats.failed_files:
            _record_file_outcome(stats, path=file_path, status="ok")
    except Exception as exc:
        message = f"{source_key}: {exc}"
        log.error("  Ingest failed for %s", message, exc_info=True)
        stats.errors.append(message)
        stats.failed_files.append(source_key)
        hash_tracker.remove_keys({source_key})
        _record_file_outcome(stats, path=file_path, status="failed", error=message)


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
    ingest_source: str = "api:ingest",
    scope_fields: dict | None = None,
) -> None:
    for file_idx, filepath in enumerate(all_files, start=1):
        if cancel_token is not None:
            cancel_token.check_between_files()
        from local_rag.ingest.progress import emit_ingest_progress

        emit_ingest_progress(
            on_progress,
            "ingest_file",
            file_idx,
            total_files,
            file_name=filepath.name,
            file_path=str(filepath),
            stage="start",
        )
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
            ingest_source=ingest_source,
            scope_fields=scope_fields,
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
        source_key = ingest_source_key(
            filepath,
            staging_roots=staging_roots,
            project_id=hash_tracker.project_id,
        )
        digest = file_hash(filepath)
        if hash_tracker.should_skip(source_key, digest, clean_first=clean_first):
            if _file_has_indexed_chunks(
                collection,
                source_key,
                org_id=hash_tracker.org_id,
                project_id=hash_tracker.project_id,
            ):
                stats.unchanged += 1
                _emit_ingest_note(on_note, _unchanged_skip_note(source_key, hash_tracker))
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
    clean_first: bool,
    on_progress: Callable[[str, int, int], None] | None,
    on_note: Callable[[str], None] | None = None,
    ingest_source: str = "api:ingest",
    scope_fields: dict | None = None,
) -> None:
    from local_rag.core.config_builder import config_to_worker_dict
    from local_rag.ingest.parsers.dispatch import ensure_parsers_loaded
    from local_rag.org.context import get_active_org_id

    ensure_parsers_loaded()
    worker_config = config_to_worker_dict()
    org_id = get_active_org_id()
    if org_id:
        from local_rag.runtime.bootstrap import snapshot_org_env

        worker_config = {
            **worker_config,
            "org_id": org_id,
            "org_env": snapshot_org_env(org_id),
        }
    if hash_tracker.project_id:
        worker_config = {**worker_config, "project_id": hash_tracker.project_id}
    executor = ProcessPoolExecutor(
        max_workers=worker_count,
        initializer=init_worker_config,
        initargs=(worker_config,),
    )
    batch_size = max(1, worker_count * 2)
    try:
        completed_files = 0
        for batch_start in range(0, len(to_parse), batch_size):
            batch = to_parse[batch_start:batch_start + batch_size]
            futures = {
                executor.submit(parse_file_in_worker, str(path), ingest_source=ingest_source): str(path)
                for path in batch
            }
            for future in as_completed(futures):
                if cancel_token is not None:
                    cancel_token.check_between_files()
                file_path = futures[future]
                filepath = file_by_path[file_path]
                completed_files += 1
                from local_rag.ingest.progress import emit_ingest_progress

                emit_ingest_progress(
                    on_progress,
                    "ingest_file",
                    completed_files,
                    total_files,
                    file_name=filepath.name,
                    file_path=str(filepath),
                    stage="parse",
                )
                try:
                    parsed_chunks, q_count, d_count = future.result()
                except Exception as worker_error:
                    source_key = ingest_source_key(
                        filepath,
                        staging_roots=staging_roots,
                        project_id=hash_tracker.project_id,
                    )
                    message = f"{source_key}: {worker_error}"
                    log.error("  Worker failed for %s", message, exc_info=True)
                    stats.errors.append(message)
                    stats.failed_files.append(source_key)
                    hash_tracker.remove_keys({source_key})
                    _record_file_outcome(
                        stats,
                        path=str(filepath),
                        status="failed",
                        error=message,
                    )
                    from local_rag.telemetry.metrics import record_ingest_parse_failure

                    record_ingest_parse_failure()
                    continue
                _ingest_worker_result(
                    stats,
                    collection,
                    embedding_fn,
                    filepath,
                    parsed_chunks,
                    q_count,
                    d_count,
                    ingested_at=ingested_at,
                    staging_roots=staging_roots,
                    hash_tracker=hash_tracker,
                    cancel_token=cancel_token,
                    dry_run=dry_run,
                    clean_first=clean_first,
                    on_note=on_note,
                    scope_fields=scope_fields,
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
    ingest_source: str = "api:ingest",
) -> IngestRunStats:
    stats = IngestRunStats()
    total_files = len(all_files)
    stats.total_files = total_files
    from local_rag.ingest.chunk_meta import scope_fields_for_active_project
    from local_rag.runtime_config.access import active_rag_config

    scope_fields = scope_fields_for_active_project()
    org_id = require_active_ingest_org_id()
    hash_tracker = FileHashTracker(project_id, org_id=org_id)
    worker_count = min(total_files, active_rag_config().ingest.parse_workers)
    from local_rag.ingest.chunking_stream import streaming_chunks_enabled

    if streaming_chunks_enabled():
        worker_count = 1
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
                ingest_source=ingest_source,
                scope_fields=scope_fields,
            )
            stats.failed_file_count = len(stats.failed_files)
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
            clean_first=clean_first,
            on_progress=on_progress,
            on_note=on_note,
            ingest_source=ingest_source,
            scope_fields=scope_fields,
        )
        stats.failed_file_count = len(stats.failed_files)
        return stats
    finally:
        if not dry_run:
            hash_tracker.flush()
