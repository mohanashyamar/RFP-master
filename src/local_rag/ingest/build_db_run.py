"""File-ingest execution helpers for build_database."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Callable

from local_rag.ingest.chunking import parse_file_chunks_with_quarantine
from local_rag.ingest.chroma_persist import ingest_parsed_file
from local_rag.logger import log


class IngestRunStats:
    """Mutable counters collected while ingesting staged files."""

    def __init__(self) -> None:
        self.added = 0
        self.deleted = 0
        self.unchanged = 0
        self.quarantined = 0
        self.errors: list[str] = []


def _ingest_parsed(
    stats: IngestRunStats,
    collection,
    embedding_fn,
    filepath: Path,
    parsed_chunks: list[dict],
    *,
    ingested_at: str,
) -> None:
    added, deleted, unchanged = ingest_parsed_file(
        collection,
        embedding_fn,
        filepath,
        parsed_chunks,
        ingested_at=ingested_at,
    )
    stats.added += added
    stats.deleted += deleted
    stats.unchanged += unchanged


def _ingest_single_file(
    stats: IngestRunStats,
    collection,
    embedding_fn,
    filepath: Path,
    *,
    ingested_at: str,
) -> None:
    try:
        parsed, q_count = parse_file_chunks_with_quarantine(str(filepath))
        stats.quarantined += q_count
        _ingest_parsed(
            stats,
            collection,
            embedding_fn,
            filepath,
            parsed,
            ingested_at=ingested_at,
        )
    except Exception as exc:
        message = f"{filepath.name}: {exc}"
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
) -> None:
    stats.quarantined += q_count
    try:
        _ingest_parsed(
            stats,
            collection,
            embedding_fn,
            filepath,
            parsed_chunks,
            ingested_at=ingested_at,
        )
    except Exception as exc:
        message = f"{filepath.name}: {exc}"
        log.error(f"  Ingest failed for {message}")
        stats.errors.append(message)


def run_staged_file_ingest(
    all_files: list[Path],
    collection,
    embedding_fn,
    *,
    ingested_at: str,
    on_progress: Callable[[str, int, int], None] | None = None,
) -> IngestRunStats:
    stats = IngestRunStats()
    total_files = len(all_files)
    from local_rag.runtime_config.access import active_rag_config

    worker_count = min(total_files, active_rag_config().ingest.parse_workers)
    file_by_path = {str(path): path for path in all_files}

    if worker_count <= 1:
        for file_idx, filepath in enumerate(all_files, start=1):
            if on_progress is not None:
                on_progress("ingest_file", file_idx, total_files)
            _ingest_single_file(
                stats,
                collection,
                embedding_fn,
                filepath,
                ingested_at=ingested_at,
            )
        return stats

    with ProcessPoolExecutor(max_workers=worker_count) as executor:
        futures = {
            executor.submit(parse_file_chunks_with_quarantine, str(path)): str(path)
            for path in all_files
        }
        completed_files = 0
        for future in as_completed(futures):
            file_path = futures[future]
            filepath = file_by_path[file_path]
            completed_files += 1
            if on_progress is not None:
                on_progress("ingest_file", completed_files, total_files)
            try:
                parsed_chunks, q_count = future.result()
            except Exception as worker_error:
                message = f"{filepath.name}: {worker_error}"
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
            )
    return stats
